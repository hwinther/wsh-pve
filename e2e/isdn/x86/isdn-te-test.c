/*
 * isdn-te-test: bring up an mISDN TE port and, optionally, make a speech
 * call and check the echo.
 *
 * A guest-side check for an emulated ISDN card under Linux's mISDN (the
 * kernel's "hfcpci" driver on QEMU's hfc-s-pci, for example) against the
 * NT exchange of e2e/isdn. It needs only the kernel: mISDNuser is not
 * packaged any more, so the few Q.931 messages of one call are built here.
 *
 *   isdn-te-test [-d dev] [-c number] [-s seconds]
 *
 * Without -c it lists the device, opens layer 2 (LAPD, TE, automatic TEI),
 * which activates layer 1, and waits for DL_ESTABLISH_CNF. With -c it then
 * sends SETUP (speech, A-law) to the number, answers CONNECT, opens the B
 * channel the exchange chose as raw octets, sends -s seconds of a
 * pseudo-random A-law sequence, compares what comes back with it, and
 * clears the call. The exit status is 0 if every step worked (and, with
 * -c, at least 90% of the octets came back in order).
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

/* From the kernel's include/linux/mISDNif.h (not exported to user space) */
#define MISDN_AF            34      /* AF_ISDN */
#define ISDN_P_BASE         0x00
#define ISDN_P_LAPD_TE      0x10
#define ISDN_P_B_RAW        0x21

#define PH_ACTIVATE_REQ     0x0101
#define PH_DEACTIVATE_REQ   0x0201
#define PH_DATA_REQ         0x2001
#define PH_ACTIVATE_IND     0x0102
#define PH_DEACTIVATE_IND   0x0202
#define PH_DATA_IND         0x2002
#define PH_DATA_CNF         0x6002
#define MPH_ACTIVATE_IND    0x0502
#define MPH_DEACTIVATE_IND  0x0602
#define DL_ESTABLISH_REQ    0x1004
#define DL_RELEASE_REQ      0x1104
#define DL_DATA_REQ         0x3004
#define DL_ESTABLISH_IND    0x1008
#define DL_ESTABLISH_CNF    0x5008
#define DL_RELEASE_IND      0x1108
#define DL_RELEASE_CNF      0x5108
#define DL_DATA_IND         0x3008
#define DL_UNITDATA_IND     0x3108
#define DL_INFORMATION_IND  0x0008
#define MISDN_ID_ANY        0xffff

#define IMGETCOUNT          _IOR('I', 67, int)
#define IMGETDEVINFO        _IOR('I', 68, int)

struct sockaddr_mISDN {
    sa_family_t family;
    unsigned char dev;
    unsigned char channel;
    unsigned char sapi;
    unsigned char tei;
};

struct mISDNhead {
    unsigned int prim;
    unsigned int id;
} __attribute__((packed));

struct mISDN_devinfo {
    unsigned int id;
    unsigned int Dprotocols;
    unsigned int Bprotocols;
    unsigned int protocol;
    unsigned char channelmap[16];
    unsigned int nrbchan;
    char name[20];
};

#define HDR                 sizeof(struct mISDNhead)

/* Q.931 */
#define Q931_PD             0x08
#define MT_ALERTING         0x01
#define MT_CALL_PROCEEDING  0x02
#define MT_SETUP            0x05
#define MT_CONNECT          0x07
#define MT_CONNECT_ACK      0x0f
#define MT_DISCONNECT       0x45
#define MT_RELEASE          0x4d
#define MT_RELEASE_COMPLETE 0x5a
#define IE_CAUSE            0x08
#define IE_CHANNEL_ID       0x18

static const char *prim_name(unsigned int p)
{
    switch (p) {
    case PH_ACTIVATE_IND: return "PH_ACTIVATE_IND";
    case PH_DEACTIVATE_IND: return "PH_DEACTIVATE_IND";
    case MPH_ACTIVATE_IND: return "MPH_ACTIVATE_IND";
    case MPH_DEACTIVATE_IND: return "MPH_DEACTIVATE_IND";
    case DL_ESTABLISH_IND: return "DL_ESTABLISH_IND";
    case DL_ESTABLISH_CNF: return "DL_ESTABLISH_CNF";
    case DL_RELEASE_IND: return "DL_RELEASE_IND";
    case DL_RELEASE_CNF: return "DL_RELEASE_CNF";
    case DL_DATA_IND: return "DL_DATA_IND";
    case DL_UNITDATA_IND: return "DL_UNITDATA_IND";
    case DL_INFORMATION_IND: return "DL_INFORMATION_IND";
    default: return "?";
    }
}

static double now(void)
{
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

/* Receive one message within ms; its length, 0 on timeout */
static int recv_msg(int fd, uint8_t *buf, int size, int ms)
{
    struct pollfd p = { .fd = fd, .events = POLLIN };
    int n;

    if (poll(&p, 1, ms) <= 0) {
        return 0;
    }
    n = recv(fd, buf, size, 0);
    return n < 0 ? 0 : n;
}

static int send_prim(int fd, unsigned int prim, unsigned int id,
                     const uint8_t *data, int len)
{
    uint8_t buf[2048];
    struct mISDNhead *h = (struct mISDNhead *)buf;

    h->prim = prim;
    h->id = id;
    if (len) {
        memcpy(buf + HDR, data, len);
    }
    return send(fd, buf, HDR + len, 0);
}

static void dump(const char *what, const uint8_t *d, int len)
{
    int i;

    printf("%s", what);
    for (i = 0; i < len; i++) {
        printf(" %02x", d[i]);
    }
    printf("\n");
}

/* The next Q.931 message on layer 2; its type, or -1 on timeout */
static int q931_wait(int fd, uint8_t cref, uint8_t *msg, int *mlen, int ms)
{
    double end = now() + ms / 1000.0;
    uint8_t buf[2048];

    while (now() < end) {
        int n = recv_msg(fd, buf, sizeof(buf), (int)((end - now()) * 1000) + 1);
        struct mISDNhead *h = (struct mISDNhead *)buf;

        if (n < (int)HDR) {
            continue;
        }
        if (h->prim != DL_DATA_IND && h->prim != DL_UNITDATA_IND) {
            printf("L2: %s (0x%04x) id 0x%x\n", prim_name(h->prim), h->prim,
                   h->id);
            continue;
        }
        n -= HDR;
        dump("Q.931 in:", buf + HDR, n);
        if (n < 4 || buf[HDR] != Q931_PD || buf[HDR + 1] != 1 ||
            (buf[HDR + 2] & 0x7f) != cref) {
            continue;
        }
        memcpy(msg, buf + HDR, n);
        *mlen = n;
        return msg[3];
    }
    return -1;
}

/* An information element in a Q.931 message (after the header) */
static const uint8_t *q931_ie(const uint8_t *msg, int len, uint8_t id,
                              int *ielen)
{
    int i = 4;

    while (i < len) {
        uint8_t e = msg[i];

        if (e & 0x80) {         /* single octet */
            i++;
            continue;
        }
        if (i + 1 >= len) {
            break;
        }
        if (e == id) {
            *ielen = msg[i + 1];
            return msg + i + 2;
        }
        i += 2 + msg[i + 1];
    }
    return NULL;
}

static int q931_send(int fd, uint8_t cref, uint8_t mt, const uint8_t *ies,
                     int ilen)
{
    uint8_t m[256] = { Q931_PD, 1, cref, mt };

    memcpy(m + 4, ies, ilen);
    dump("Q.931 out:", m, 4 + ilen);
    return send_prim(fd, DL_DATA_REQ, MISDN_ID_ANY, m, 4 + ilen);
}

static uint32_t lfsr = 0xace1;

static uint8_t next_octet(void)
{
    lfsr = (lfsr >> 1) ^ (-(lfsr & 1u) & 0xb400u);
    return lfsr & 0xff;
}

/* The B channel: send seconds of octets, keep what comes back */
static int b_echo(int dev, int ch, int seconds)
{
    struct sockaddr_mISDN a = { .family = MISDN_AF, .dev = dev, .channel = ch };
    int fd = socket(MISDN_AF, SOCK_DGRAM, ISDN_P_B_RAW);
    int total = seconds * 8000, sent = 0, got = 0, i, best = 0, at = -1;
    int refused = 0, queued = 0, cnf = 0;
    uint8_t *tx = malloc(total), *rx = malloc(2 * total + 8000);
    uint8_t buf[4096];
    double t0, next;

    if (fd < 0 || bind(fd, (struct sockaddr *)&a, sizeof(a)) < 0) {
        perror("B channel socket");
        return -1;
    }
    for (i = 0; i < total; i++) {
        tx[i] = next_octet();
    }
    send_prim(fd, PH_ACTIVATE_REQ, MISDN_ID_ANY, NULL, 0);
    for (i = 0; i < 50; i++) {
        int n = recv_msg(fd, buf, sizeof(buf), 100);

        if (n >= (int)HDR && ((struct mISDNhead *)buf)->prim == PH_ACTIVATE_IND) {
            printf("B%d: PH_ACTIVATE_IND\n", ch);
            break;
        }
    }
    /*
     * The card sends from its FIFO at the line's own 8000 octets a second,
     * and a FIFO that runs empty repeats its last octet: the far end sees a
     * slip. The driver fills the FIFO from one packet, confirms it
     * (PH_DATA_CNF) when it takes it, holds one more and refuses a third.
     * So the test keeps one unconfirmed packet queued and sends the next as
     * the driver confirms it: it runs at the card's clock, about 50 ms
     * ahead. Until the first confirm (or without any), every 20 ms.
     */
    t0 = now();
    next = t0;
    while (now() < t0 + seconds + 2) {
        int n;

        while (sent < total && (cnf ? queued < 1 : now() >= next)) {
            int len = total - sent < 160 ? total - sent : 160;

            if (send_prim(fd, PH_DATA_REQ, MISDN_ID_ANY, tx + sent, len) < 0) {
                refused++;      /* the driver's queue was full: lost */
            }
            sent += len;
            queued++;
            next += 0.02;
            if (!cnf && sent == 160) {
                next = now();   /* a second packet at once: 40 ms ahead */
            }
        }
        n = recv_msg(fd, buf, sizeof(buf), 5);
        if (n >= (int)HDR && ((struct mISDNhead *)buf)->prim == PH_DATA_CNF) {
            cnf++;
            queued--;
            continue;
        }
        if (n > (int)HDR && ((struct mISDNhead *)buf)->prim == PH_DATA_IND &&
            got + n - (int)HDR <= 2 * total + 8000) {
            memcpy(rx + got, buf + HDR, n - HDR);
            got += n - HDR;
        }
    }
    send_prim(fd, PH_DEACTIVATE_REQ, MISDN_ID_ANY, NULL, 0);
    /*
     * Where each block of 32 octets came back, in order: an echo through
     * RTP may slip a packet (a jitter buffer that drops or repeats one),
     * which moves the rest without losing it.
     */
    {
        int blocks = total / 32, found = 0, slips = 0, from = 0, delta = 0;

        for (i = 0; i < blocks; i++) {
            /* near the last block found: the sequence repeats every 65535 */
            int span = got - from < 4096 ? got - from : 4096;
            uint8_t *p = memmem(rx + from, span, tx + i * 32, 32);

            if (!p) {
                continue;
            }
            if (!found) {
                at = p - rx;
            } else if ((int)(p - rx) - i * 32 != delta) {
                slips++;
            }
            delta = (p - rx) - i * 32;
            from = p - rx + 32;
            found++;
        }
        best = found * 32;
        printf("B%d: sent %d octets, received %d; the echo starts at octet %d "
               "(%.1f ms); %d of %d blocks of 32 octets came back in order, "
               "with %d slips (%d packets refused by the driver, %d confirmed)"
               "\n", ch, sent, got, at, at * 0.125, found, blocks, slips,
               refused, cnf);
    }
    close(fd);
    return best * 10 >= total * 9 ? 0 : -1;
}

int main(int argc, char **argv)
{
    int dev = 0, seconds = 3, opt, base, cnt = 0, fd, n, i, ret = 1;
    const char *number = NULL;
    struct mISDN_devinfo di;
    struct sockaddr_mISDN a = { .family = MISDN_AF };
    uint8_t buf[2048], msg[512];
    int mlen, mt, bch = 0;
    double t0;

    setvbuf(stdout, NULL, _IOLBF, 0);
    while ((opt = getopt(argc, argv, "d:c:s:")) != -1) {
        switch (opt) {
        case 'd': dev = atoi(optarg); break;
        case 'c': number = optarg; break;
        case 's': seconds = atoi(optarg); break;
        default:
            fprintf(stderr, "usage: %s [-d dev] [-c number] [-s seconds]\n",
                    argv[0]);
            return 2;
        }
    }

    base = socket(MISDN_AF, SOCK_RAW, ISDN_P_BASE);
    if (base < 0 || ioctl(base, IMGETCOUNT, &cnt) < 0) {
        perror("mISDN base socket");
        return 1;
    }
    printf("mISDN: %d device(s)\n", cnt);
    memset(&di, 0, sizeof(di));
    di.id = dev;
    if (cnt <= dev || ioctl(base, IMGETDEVINFO, &di) < 0) {
        printf("mISDN: no device %d\n", dev);
        return 1;
    }
    printf("mISDN: device %d \"%s\": %d B channels, D protocols 0x%x, "
           "B protocols 0x%x\n", di.id, di.name, di.nrbchan, di.Dprotocols,
           di.Bprotocols);
    close(base);

    /* layer 2: LAPD as a TE, automatic TEI; establishing it activates L1 */
    fd = socket(MISDN_AF, SOCK_DGRAM, ISDN_P_LAPD_TE);
    a.dev = dev;
    a.channel = 0;
    a.sapi = 0;
    a.tei = 127;                /* group TEI: ask the network for one */
    if (fd < 0 || bind(fd, (struct sockaddr *)&a, sizeof(a)) < 0) {
        perror("LAPD socket");
        return 1;
    }
    t0 = now();
    send_prim(fd, DL_ESTABLISH_REQ, MISDN_ID_ANY, NULL, 0);
    for (i = 0; i < 100; i++) {
        struct mISDNhead *h = (struct mISDNhead *)buf;

        n = recv_msg(fd, buf, sizeof(buf), 100);
        if (n < (int)HDR) {
            continue;
        }
        printf("L2: %s (0x%04x) id 0x%x after %.0f ms\n", prim_name(h->prim),
               h->prim, h->id, (now() - t0) * 1000);
        if (h->prim == DL_INFORMATION_IND && n >= (int)HDR + 4) {
            printf("L2: TEI %u\n", (h->id >> 8) & 0xff);
        }
        if (h->prim == DL_ESTABLISH_CNF || h->prim == DL_ESTABLISH_IND) {
            break;
        }
        /*
         * The exchange may deactivate the line under a first attempt (the
         * lab's relay audits the TEIs on connect): ask again.
         */
        if (h->prim == DL_RELEASE_IND) {
            printf("L2: asking again\n");
            send_prim(fd, DL_ESTABLISH_REQ, MISDN_ID_ANY, NULL, 0);
        }
    }
    if (i == 100) {
        printf("FAIL: layer 2 did not come up\n");
        return 1;
    }
    printf("OK: layer 2 established\n");
    if (!number) {
        close(fd);
        return 0;
    }

    /* a speech call: SETUP, then CONNECT */
    {
        uint8_t ies[64];
        int k = 0, len = strlen(number);

        ies[k++] = 0x04; ies[k++] = 3;          /* bearer capability */
        ies[k++] = 0x80;                        /* CCITT, speech */
        ies[k++] = 0x90;                        /* circuit, 64 kbit/s */
        ies[k++] = 0xa3;                        /* layer 1: A-law */
        ies[k++] = IE_CHANNEL_ID; ies[k++] = 1;
        ies[k++] = 0x83;                        /* basic interface, any */
        ies[k++] = 0x70; ies[k++] = len + 1;    /* called party number */
        ies[k++] = 0x81;                        /* unknown, ISDN plan */
        memcpy(ies + k, number, len);
        k += len;
        q931_send(fd, 0x01, MT_SETUP, ies, k);
    }
    t0 = now();
    while ((mt = q931_wait(fd, 0x01, msg, &mlen, 10000)) >= 0) {
        const uint8_t *ie;
        int il;

        ie = q931_ie(msg, mlen, IE_CHANNEL_ID, &il);
        if (ie && il >= 1 && (ie[0] & 3) && (ie[0] & 3) != 3) {
            bch = ie[0] & 3;
        }
        if (mt == MT_CONNECT) {
            printf("Q.931: CONNECT after %.0f ms, B%d\n",
                   (now() - t0) * 1000, bch);
            q931_send(fd, 0x01, MT_CONNECT_ACK, NULL, 0);
            break;
        }
        if (mt == MT_DISCONNECT || mt == MT_RELEASE ||
            mt == MT_RELEASE_COMPLETE) {
            ie = q931_ie(msg, mlen, IE_CAUSE, &il);
            printf("FAIL: the call was cleared, cause %d\n",
                   ie && il >= 2 ? ie[1] & 0x7f : -1);
            if (mt != MT_RELEASE_COMPLETE) {
                q931_send(fd, 0x01, MT_RELEASE_COMPLETE, NULL, 0);
            }
            return 1;
        }
        printf("Q.931: message type 0x%02x\n", mt);
    }
    if (mt != MT_CONNECT || !bch) {
        printf("FAIL: no CONNECT with a B channel\n");
        return 1;
    }
    ret = b_echo(dev, bch, seconds) ? 1 : 0;

    /* clear: DISCONNECT, RELEASE, RELEASE COMPLETE */
    {
        static const uint8_t cause[] = { IE_CAUSE, 2, 0x80, 0x90 };

        q931_send(fd, 0x01, MT_DISCONNECT, cause, sizeof(cause));
    }
    while ((mt = q931_wait(fd, 0x01, msg, &mlen, 5000)) >= 0) {
        if (mt == MT_RELEASE) {
            q931_send(fd, 0x01, MT_RELEASE_COMPLETE, NULL, 0);
            printf("Q.931: call cleared\n");
            break;
        }
        if (mt == MT_RELEASE_COMPLETE) {
            printf("Q.931: call cleared\n");
            break;
        }
    }
    printf(ret ? "FAIL: the echo did not match\n" : "OK: the echo matched\n");
    close(fd);
    return ret;
}
