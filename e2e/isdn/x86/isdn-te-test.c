/*
 * isdn-te-test: bring up an mISDN TE port, make or answer a call, and check
 * the B channel.
 *
 * A guest-side check for an emulated ISDN card under Linux's mISDN (the
 * kernel's "hfcpci" driver on QEMU's hfc-s-pci, for example) against the
 * NT exchange of e2e/isdn. It needs only the kernel: mISDNuser is not
 * packaged any more, so the few Q.931 messages of a call are built here.
 *
 *   isdn-te-test [-d dev] [-c number [-D] | -a [-w seconds]]
 *                [-s seconds] [-f file] [-o file] [-P pppd+options]
 *
 * Without -c or -a it lists the device, opens layer 2 (LAPD, TE, automatic
 * TEI), which activates layer 1, and waits for DL_ESTABLISH_CNF.
 *
 * -c calls the number: a speech call (A-law), or with -D a data call
 * (unrestricted digital, 64 kbit/s) whose B channel is opened for HDLC.
 * -a waits up to -w seconds (60) for a call from the network, answers it
 * on the B channel the network chose, speech or data as offered.
 *
 * On the B channel:
 *  - speech, calling: -s seconds of a pseudo-random A-law sequence, and a
 *    check that it comes back (an echo peer); answering: what comes in goes
 *    back out until the caller hangs up;
 *  - data with -P: pppd on a pty (its options after -P, '+' for spaces),
 *    its frames in the B channel's HDLC frames, until pppd exits or the
 *    call is cleared;
 *  - data with -f: the file in frames of 80 bytes, each to be answered
 *    with "ACK" (SunISDN's isdns does the same, and isdnr answers so);
 *  - data with -o: each frame into the file, answered with "ACK" (as
 *    isdnr), until the caller hangs up;
 *  - data, otherwise: calling, -s seconds of numbered frames, and a check
 *    that they come back (an echo peer); answering, every frame goes back.
 *
 * The exit status is 0 if every step worked.
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

/* From the kernel's include/linux/mISDNif.h (not exported to user space) */
#define MISDN_AF            34      /* AF_ISDN */
#define ISDN_P_BASE         0x00
#define ISDN_P_LAPD_TE      0x10
#define ISDN_P_B_RAW        0x21
#define ISDN_P_B_HDLC       0x22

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

/* ---- calls ---- */

#define IE_BEARER           0x04
#define IE_CALLING          0x6c
#define IE_CALLED           0x70

static int l2_up;

/* Note what layer 2 tells us, for the messages q931 waits skip */
static void l2_note(unsigned int prim)
{
    if (prim == DL_ESTABLISH_CNF || prim == DL_ESTABLISH_IND) {
        l2_up = 1;
    } else if (prim == DL_RELEASE_IND || prim == DL_RELEASE_CNF) {
        l2_up = 0;
    }
}

/* Layer 2 up (again): DL_ESTABLISH_REQ, asked twice if the line drops */
static int l2_establish(int fd, int tries)
{
    uint8_t buf[2048];
    double t0 = now();
    int i;

    send_prim(fd, DL_ESTABLISH_REQ, MISDN_ID_ANY, NULL, 0);
    for (i = 0; i < 100; i++) {
        struct mISDNhead *h = (struct mISDNhead *)buf;
        int n = recv_msg(fd, buf, sizeof(buf), 100);

        if (n < (int)HDR) {
            continue;
        }
        printf("L2: %s (0x%04x) id 0x%x after %.0f ms\n", prim_name(h->prim),
               h->prim, h->id, (now() - t0) * 1000);
        if (h->prim == DL_INFORMATION_IND && n >= (int)HDR + 4) {
            printf("L2: TEI %u\n", (h->id >> 8) & 0xff);
        }
        l2_note(h->prim);
        if (l2_up) {
            return 0;
        }
        /*
         * The exchange may deactivate the line under a first attempt (the
         * lab's relay audits the TEIs on connect): ask again.
         */
        if (h->prim == DL_RELEASE_IND && --tries > 0) {
            printf("L2: asking again\n");
            send_prim(fd, DL_ESTABLISH_REQ, MISDN_ID_ANY, NULL, 0);
        }
    }
    return -1;
}

/* SETUP to the number; the B channel of the CONNECT, 0 if none */
static int call_out(int fd, const char *number, int data)
{
    uint8_t ies[64], msg[512];
    int k = 0, len = strlen(number), mt, mlen, bch = 0;
    double t0;

    ies[k++] = IE_BEARER;
    if (data) {
        ies[k++] = 2;
        ies[k++] = 0x88;                    /* CCITT, unrestricted digital */
        ies[k++] = 0x90;                    /* circuit, 64 kbit/s */
    } else {
        ies[k++] = 3;
        ies[k++] = 0x80;                    /* CCITT, speech */
        ies[k++] = 0x90;                    /* circuit, 64 kbit/s */
        ies[k++] = 0xa3;                    /* layer 1: A-law */
    }
    ies[k++] = IE_CHANNEL_ID; ies[k++] = 1;
    ies[k++] = 0x83;                        /* basic interface, any */
    ies[k++] = IE_CALLED; ies[k++] = len + 1;
    ies[k++] = 0x81;                        /* unknown, ISDN plan */
    memcpy(ies + k, number, len);
    k += len;
    q931_send(fd, 0x01, MT_SETUP, ies, k);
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
            return bch;
        }
        if (mt == MT_DISCONNECT || mt == MT_RELEASE ||
            mt == MT_RELEASE_COMPLETE) {
            ie = q931_ie(msg, mlen, IE_CAUSE, &il);
            printf("FAIL: the call was cleared, cause %d\n",
                   ie && il >= 2 ? ie[1] & 0x7f : -1);
            if (mt != MT_RELEASE_COMPLETE) {
                q931_send(fd, 0x01, MT_RELEASE_COMPLETE, NULL, 0);
            }
            return 0;
        }
        printf("Q.931: message type 0x%02x\n", mt);
    }
    return 0;
}

/*
 * Wait for a SETUP from the network and answer it: CONNECT on the B
 * channel it offers, then CONNECT ACKNOWLEDGE. Its call reference, the B
 * channel and whether it is a data call; the B channel is 0 on failure.
 */
static int call_in(int fd, int seconds, uint8_t *cref, int *data)
{
    double end = now() + seconds;
    uint8_t buf[2048], msg[512], ies[8];
    int bch = 0, n, mt, mlen;

    while (now() < end) {
        struct mISDNhead *h = (struct mISDNhead *)buf;
        const uint8_t *ie;
        int il;

        n = recv_msg(fd, buf, sizeof(buf), 200);
        if (n < (int)HDR) {
            continue;
        }
        if (h->prim != DL_DATA_IND && h->prim != DL_UNITDATA_IND) {
            printf("L2: %s (0x%04x) id 0x%x\n", prim_name(h->prim), h->prim,
                   h->id);
            l2_note(h->prim);
            continue;
        }
        n -= HDR;
        dump("Q.931 in:", buf + HDR, n);
        if (n < 4 || buf[HDR] != Q931_PD || buf[HDR + 1] != 1 ||
            buf[HDR + 3] != MT_SETUP) {
            continue;
        }
        memcpy(msg, buf + HDR, n);
        mlen = n;
        *cref = msg[2] & 0x7f;
        ie = q931_ie(msg, mlen, IE_CHANNEL_ID, &il);
        bch = ie && il >= 1 ? ie[0] & 3 : 0;
        ie = q931_ie(msg, mlen, IE_BEARER, &il);
        *data = ie && il >= 1 && (ie[0] & 0x1f) == 0x08;
        ie = q931_ie(msg, mlen, IE_CALLING, &il);
        printf("Q.931: SETUP, %s call from %.*s on B%d\n",
               *data ? "data" : "speech", ie && il > 2 ? il - 2 : 0,
               ie && il > 2 ? (const char *)ie + 2 : "", bch);
        if (bch != 1 && bch != 2) {
            printf("FAIL: no B channel offered\n");
            return 0;
        }
        break;
    }
    if (!bch) {
        printf("FAIL: no call in %d s\n", seconds);
        return 0;
    }
    /* in point-to-multipoint the SETUP came as UI: layer 2 for the answer */
    if (!l2_up && l2_establish(fd, 2) < 0) {
        printf("FAIL: layer 2 for the answer\n");
        return 0;
    }
    ies[0] = IE_CHANNEL_ID;
    ies[1] = 1;
    ies[2] = 0x88 | bch;                    /* basic interface, exclusive */
    q931_send(fd, *cref | 0x80, MT_CONNECT, ies, 3);
    while ((mt = q931_wait(fd, *cref, msg, &mlen, 10000)) >= 0) {
        if (mt == MT_CONNECT_ACK) {
            printf("Q.931: CONNECT ACKNOWLEDGE, B%d\n", bch);
            return bch;
        }
        if (mt == MT_DISCONNECT || mt == MT_RELEASE ||
            mt == MT_RELEASE_COMPLETE) {
            printf("FAIL: the call was cleared before it was connected\n");
            if (mt != MT_RELEASE_COMPLETE) {
                q931_send(fd, *cref | 0x80, MT_RELEASE_COMPLETE, NULL, 0);
            }
            return 0;
        }
    }
    printf("FAIL: no CONNECT ACKNOWLEDGE\n");
    return 0;
}

/* We hang up: DISCONNECT, RELEASE, RELEASE COMPLETE */
static void call_clear(int fd, uint8_t cref)
{
    static const uint8_t cause[] = { IE_CAUSE, 2, 0x80, 0x90 };
    uint8_t msg[512];
    int mt, mlen;

    q931_send(fd, cref, MT_DISCONNECT, cause, sizeof(cause));
    while ((mt = q931_wait(fd, cref & 0x7f, msg, &mlen, 5000)) >= 0) {
        if (mt == MT_RELEASE) {
            q931_send(fd, cref, MT_RELEASE_COMPLETE, NULL, 0);
            printf("Q.931: call cleared\n");
            return;
        }
        if (mt == MT_RELEASE_COMPLETE) {
            printf("Q.931: call cleared\n");
            return;
        }
    }
}

/* The network hangs up (mt as it came): RELEASE, RELEASE COMPLETE */
static void call_cleared(int fd, uint8_t cref, int mt)
{
    uint8_t msg[512];
    int mlen;

    if (mt == MT_DISCONNECT) {
        q931_send(fd, cref, MT_RELEASE, NULL, 0);
        while ((mt = q931_wait(fd, cref & 0x7f, msg, &mlen, 5000)) >= 0) {
            if (mt == MT_RELEASE_COMPLETE || mt == MT_RELEASE) {
                break;
            }
        }
    } else if (mt == MT_RELEASE) {
        q931_send(fd, cref, MT_RELEASE_COMPLETE, NULL, 0);
    }
    printf("Q.931: cleared by the network\n");
}

/* A Q.931 message on layer 2 now, without waiting: its type, else -1 */
static int q931_poll(int fd, uint8_t cref)
{
    uint8_t buf[2048];
    struct mISDNhead *h = (struct mISDNhead *)buf;
    int n = recv(fd, buf, sizeof(buf), MSG_DONTWAIT);

    if (n < (int)HDR) {
        return -1;
    }
    if (h->prim != DL_DATA_IND && h->prim != DL_UNITDATA_IND) {
        l2_note(h->prim);
        return -1;
    }
    n -= HDR;
    dump("Q.931 in:", buf + HDR, n);
    if (n < 4 || buf[HDR] != Q931_PD || buf[HDR + 1] != 1 ||
        (buf[HDR + 2] & 0x7f) != cref) {
        return -1;
    }
    return buf[HDR + 3];
}

/* ---- the B channel ---- */

/* Open a B channel (ISDN_P_B_RAW or ISDN_P_B_HDLC) and activate it */
static int b_open(int dev, int ch, int proto)
{
    struct sockaddr_mISDN a = { .family = MISDN_AF, .dev = dev, .channel = ch };
    int fd = socket(MISDN_AF, SOCK_DGRAM, proto);
    uint8_t buf[256];
    int i;

    if (fd < 0 || bind(fd, (struct sockaddr *)&a, sizeof(a)) < 0) {
        perror("B channel socket");
        return -1;
    }
    send_prim(fd, PH_ACTIVATE_REQ, MISDN_ID_ANY, NULL, 0);
    for (i = 0; i < 50; i++) {
        int n = recv_msg(fd, buf, sizeof(buf), 100);

        if (n >= (int)HDR && ((struct mISDNhead *)buf)->prim == PH_ACTIVATE_IND) {
            printf("B%d: PH_ACTIVATE_IND (%s)\n", ch,
                   proto == ISDN_P_B_HDLC ? "HDLC" : "raw");
            return fd;
        }
    }
    printf("FAIL: B%d did not activate\n", ch);
    close(fd);
    return -1;
}

/*
 * Frames to send on an HDLC B channel. The driver takes one frame
 * (PH_DATA_CNF), holds one more and refuses a third, so one frame at a
 * time goes to it unconfirmed; the rest wait here.
 */
#define BQ_FRAMES   256
#define BQ_MAX      2048

typedef struct BQueue {
    int fd;
    int unconfirmed;
    double sent_at;
    int head, n;
    int len[BQ_FRAMES];
    uint8_t data[BQ_FRAMES][BQ_MAX];
    long frames_out, frames_in, octets_out, octets_in, dropped;
} BQueue;

static void bq_pump(BQueue *q)
{
    /* without a confirm in 200 ms, go on anyway */
    if (q->unconfirmed && now() - q->sent_at > 0.2) {
        q->unconfirmed = 0;
    }
    while (q->n && !q->unconfirmed) {
        int i = q->head;

        if (send_prim(q->fd, PH_DATA_REQ, MISDN_ID_ANY, q->data[i],
                      q->len[i]) < 0) {
            if (errno == EBUSY || errno == EAGAIN) {
                q->unconfirmed = 1;
                q->sent_at = now();
                return;
            }
            q->dropped++;
        } else {
            q->frames_out++;
            q->octets_out += q->len[i];
            q->unconfirmed = 1;
            q->sent_at = now();
        }
        q->head = (q->head + 1) % BQ_FRAMES;
        q->n--;
    }
}

static void bq_put(BQueue *q, const uint8_t *data, int len)
{
    int i;

    if (q->n == BQ_FRAMES || len <= 0 || len > BQ_MAX) {
        q->dropped++;
        return;
    }
    i = (q->head + q->n) % BQ_FRAMES;
    memcpy(q->data[i], data, len);
    q->len[i] = len;
    q->n++;
    bq_pump(q);
}

/* A message from the B channel: a frame's length (into frame), else -1 */
static int bq_recv(BQueue *q, uint8_t *frame, int max)
{
    uint8_t buf[BQ_MAX + HDR];
    struct mISDNhead *h = (struct mISDNhead *)buf;
    int n = recv(q->fd, buf, sizeof(buf), MSG_DONTWAIT);

    if (n < (int)HDR) {
        return -1;
    }
    if (h->prim == PH_DATA_CNF) {
        q->unconfirmed = 0;
        bq_pump(q);
        return -1;
    }
    if (h->prim != PH_DATA_IND) {
        return -1;
    }
    n -= HDR;
    if (n > max) {
        n = max;
    }
    memcpy(frame, buf + HDR, n);
    q->frames_in++;
    q->octets_in += n;
    return n;
}

/* ---- PPP's asynchronous framing (RFC 1662), to and from pppd ---- */

static uint16_t fcs16(const uint8_t *d, int n)
{
    uint16_t crc = 0xffff;
    int i, k;

    for (i = 0; i < n; i++) {
        crc ^= d[i];
        for (k = 0; k < 8; k++) {
            crc = (crc & 1) ? (crc >> 1) ^ 0x8408 : crc >> 1;
        }
    }
    return crc;
}

static int async_put(uint8_t *out, int k, uint8_t c)
{
    if (c == 0x7e || c == 0x7d || c < 0x20) {
        out[k++] = 0x7d;
        c ^= 0x20;
    }
    out[k++] = c;
    return k;
}

/* A frame (no FCS) in asynchronous framing, for pppd */
static int async_frame(const uint8_t *in, int n, uint8_t *out)
{
    uint16_t fcs = ~fcs16(in, n);
    int i, k = 0;

    out[k++] = 0x7e;
    for (i = 0; i < n; i++) {
        k = async_put(out, k, in[i]);
    }
    k = async_put(out, k, fcs & 0xff);
    k = async_put(out, k, fcs >> 8);
    out[k++] = 0x7e;
    return k;
}

typedef struct AsyncIn {
    uint8_t buf[BQ_MAX + 2];
    int len, esc;
    long bad;
} AsyncIn;

/* Octets from pppd; each whole frame with a good FCS goes to the B queue */
static void async_in(AsyncIn *a, const uint8_t *d, int n, BQueue *q)
{
    int i;

    for (i = 0; i < n; i++) {
        uint8_t c = d[i];

        if (c == 0x7e) {
            if (a->len >= 4 && fcs16(a->buf, a->len) == 0xf0b8) {
                bq_put(q, a->buf, a->len - 2);
            } else if (a->len) {
                a->bad++;
            }
            a->len = 0;
            a->esc = 0;
        } else if (c == 0x7d) {
            a->esc = 1;
        } else {
            if (a->esc) {
                c ^= 0x20;
                a->esc = 0;
            }
            if (a->len < (int)sizeof(a->buf)) {
                a->buf[a->len++] = c;
            }
        }
    }
}

/* pppd on a pty: the pty's master, -1 on failure */
static int ppp_start(const char *opts, pid_t *pid)
{
    char *args = strdup(opts), *argv[64], *p, *slave;
    struct termios t;
    int m = posix_openpt(O_RDWR | O_NOCTTY), s, argc = 0;

    if (m < 0 || grantpt(m) < 0 || unlockpt(m) < 0 || !(slave = ptsname(m))) {
        perror("pty");
        return -1;
    }
    s = open(slave, O_RDWR | O_NOCTTY);
    if (s < 0 || tcgetattr(s, &t) < 0) {
        perror(slave);
        return -1;
    }
    cfmakeraw(&t);
    tcsetattr(s, TCSANOW, &t);
    argv[argc++] = "/usr/sbin/pppd";
    argv[argc++] = slave;
    argv[argc++] = "nodetach";          /* its exit ends the call */
    argv[argc++] = "logfd";             /* no syslog here: its log to stderr */
    argv[argc++] = "2";
    for (p = args; *p; p++) {
        if (*p == '+') {
            *p = ' ';
        }
    }
    for (p = strtok(args, " "); p && argc < 62; p = strtok(NULL, " ")) {
        argv[argc++] = p;
    }
    argv[argc] = NULL;
    printf("PPP: %s", argv[0]);
    for (s = 1; s < argc; s++) {
        printf(" %s", argv[s]);
    }
    printf("\n");
    *pid = fork();
    if (*pid == 0) {
        close(m);
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(127);
    }
    fcntl(m, F_SETFL, O_NONBLOCK);
    return m;
}

/* POSIX cksum (CRC-32, polynomial 04C11DB7h, the length after the data) */
static uint32_t cksum_add(uint32_t crc, const uint8_t *d, size_t n)
{
    size_t i;
    int k;

    for (i = 0; i < n; i++) {
        crc ^= (uint32_t)d[i] << 24;
        for (k = 0; k < 8; k++) {
            crc = (crc & 0x80000000u) ? (crc << 1) ^ 0x04c11db7u : crc << 1;
        }
    }
    return crc;
}

static uint32_t cksum_end(uint32_t crc, unsigned long len)
{
    uint8_t c;

    for (; len; len >>= 8) {
        c = len & 0xff;
        crc = cksum_add(crc, &c, 1);
    }
    return ~crc;
}

/* ---- data calls ---- */

enum { DATA_ECHO_CHECK, DATA_ECHO, DATA_SEND, DATA_RECV, DATA_PPP };

/*
 * The data call's B channel in HDLC: one of the modes above, until it is
 * done, pppd exits or the network clears the call. Hangs up if the call
 * is still there. 0 if the mode's check passed.
 */
static int data_call(int dev, int lapd, uint8_t cref, int bch, int mode,
                     int seconds, const char *file, const char *ppp_opts)
{
    static BQueue q;
    static AsyncIn ai;
    uint8_t frame[BQ_MAX], out[2 * BQ_MAX + 8];
    int fd = b_open(dev, bch, ISDN_P_B_HDLC), pty = -1, ret = 1, mt = -1;
    int seq = 0, acks = 0, expect = 0, matched = 0, waiting_ack = 0;
    FILE *f = NULL;
    pid_t pid = 0;
    double t0 = now(), last = now();
    long fileoct = 0;
    uint32_t crc = 0;

    if (fd < 0) {
        return 1;
    }
    memset(&q, 0, sizeof(q));
    memset(&ai, 0, sizeof(ai));
    q.fd = fd;
    if (mode == DATA_PPP && (pty = ppp_start(ppp_opts, &pid)) < 0) {
        goto out;
    }
    if ((mode == DATA_SEND || mode == DATA_RECV) &&
        !(f = fopen(file, mode == DATA_SEND ? "rb" : "wb"))) {
        perror(file);
        goto out;
    }
    for (;;) {
        struct pollfd p[3] = {
            { .fd = lapd, .events = POLLIN },
            { .fd = fd, .events = POLLIN },
            { .fd = pty, .events = POLLIN },
        };
        int n;

        /* what to send next */
        if (mode == DATA_ECHO_CHECK && now() < t0 + seconds && q.n < 2 &&
            now() - last >= 0.02) {
            /* a numbered frame of 100 octets every 20 ms (40 kbit/s) */
            int i;

            frame[0] = seq >> 8;
            frame[1] = seq;
            for (i = 2; i < 100; i++) {
                frame[i] = next_octet();
            }
            bq_put(&q, frame, 100);
            seq++;
            last = now();
        }
        if (mode == DATA_SEND && !waiting_ack) {
            n = fread(frame, 1, 80, f);
            if (n > 0) {
                bq_put(&q, frame, n);
                crc = cksum_add(crc, frame, n);
                fileoct += n;
                waiting_ack = 1;
                last = now();
            } else {
                printf("DATA: sent %ld octets, %d ACKs, cksum %u\n", fileoct,
                       acks, cksum_end(crc, fileoct));
                ret = 0;
                break;
            }
        }
        if (mode == DATA_SEND && waiting_ack && now() - last > 10) {
            printf("FAIL: no ACK in 10 s\n");
            break;
        }
        if (mode == DATA_ECHO_CHECK && now() > t0 + seconds + 2) {
            printf("DATA: sent %d frames, %d came back in order\n", seq,
                   matched);
            ret = matched * 10 >= seq * 9 ? 0 : 1;
            break;
        }
        if (mode == DATA_PPP && pid) {
            int st;

            if (waitpid(pid, &st, WNOHANG) == pid) {
                st = WIFEXITED(st) ? WEXITSTATUS(st) : -1;
                printf("PPP: pppd exited, status %d\n", st);
                pid = 0;
                /* 5: stopped by a signal (ip-up's kill once it is done) */
                ret = (st == 0 || st == 5) && q.frames_in ? 0 : 1;
                break;
            }
        }
        if (mode != DATA_PPP && (mode == DATA_ECHO || mode == DATA_RECV) &&
            seconds && now() > t0 + seconds) {
            printf("DATA: %d s are up\n", seconds);
            ret = 0;
            break;
        }
        bq_pump(&q);
        if (poll(p, pty >= 0 ? 3 : 2, 10) <= 0) {
            continue;
        }
        if (p[0].revents & POLLIN) {
            mt = q931_poll(lapd, cref & 0x7f);
            if (mt == MT_DISCONNECT || mt == MT_RELEASE ||
                mt == MT_RELEASE_COMPLETE) {
                call_cleared(lapd, cref, mt);
                ret = (mode == DATA_RECV || mode == DATA_ECHO ||
                       mode == DATA_PPP) ? 0 : 1;
                break;
            }
            mt = -1;
        }
        if (pty >= 0 && (p[2].revents & POLLIN)) {
            n = read(pty, out, sizeof(out));
            if (n > 0) {
                async_in(&ai, out, n, &q);
            }
        }
        while ((n = bq_recv(&q, frame, sizeof(frame))) >= 0) {
            switch (mode) {
            case DATA_PPP:
                n = async_frame(frame, n, out);
                if (write(pty, out, n) != n) {
                    ai.bad++;
                }
                break;
            case DATA_ECHO:
                bq_put(&q, frame, n);
                break;
            case DATA_SEND:
                if (n == 3 && !memcmp(frame, "ACK", 3)) {
                    acks++;
                    waiting_ack = 0;
                }
                break;
            case DATA_RECV:
                fwrite(frame, 1, n, f);
                crc = cksum_add(crc, frame, n);
                fileoct += n;
                bq_put(&q, (const uint8_t *)"ACK", 3);
                break;
            case DATA_ECHO_CHECK:
                if (n == 100 && ((frame[0] << 8) | frame[1]) == expect) {
                    matched++;
                    expect++;
                } else if (n == 100) {
                    expect = ((frame[0] << 8) | frame[1]) + 1;
                }
                break;
            }
        }
    }
    printf("B%d: HDLC frames %ld out (%ld octets), %ld in (%ld octets), "
           "%ld dropped%s\n", bch, q.frames_out, q.octets_out, q.frames_in,
           q.octets_in, q.dropped, mode == DATA_PPP ? "" : "");
    if (mode == DATA_PPP) {
        printf("PPP: %ld frames from pppd with a bad FCS\n", ai.bad);
    }
    if (mode == DATA_RECV) {
        printf("DATA: received %ld octets, cksum %u\n", fileoct,
               cksum_end(crc, fileoct));
    }
out:
    if (f) {
        fclose(f);
    }
    if (pid) {
        kill(pid, SIGTERM);
        waitpid(pid, NULL, 0);
    }
    if (pty >= 0) {
        close(pty);
    }
    send_prim(fd, PH_DEACTIVATE_REQ, MISDN_ID_ANY, NULL, 0);
    close(fd);
    if (mt < 0) {
        call_clear(lapd, cref);
    }
    return ret;
}

/* Answered speech: what comes in goes back out until the caller hangs up */
static int speech_loop(int dev, int lapd, uint8_t cref, int bch, int seconds)
{
    int fd = b_open(dev, bch, ISDN_P_B_RAW), mt = -1;
    uint8_t buf[4096];
    long octets = 0;
    double t0 = now();

    if (fd < 0) {
        return 1;
    }
    while (!seconds || now() < t0 + seconds) {
        struct pollfd p[2] = {
            { .fd = lapd, .events = POLLIN }, { .fd = fd, .events = POLLIN },
        };

        if (poll(p, 2, 100) <= 0) {
            continue;
        }
        if (p[0].revents & POLLIN) {
            mt = q931_poll(lapd, cref & 0x7f);
            if (mt == MT_DISCONNECT || mt == MT_RELEASE ||
                mt == MT_RELEASE_COMPLETE) {
                call_cleared(lapd, cref, mt);
                break;
            }
            mt = -1;
        }
        if (p[1].revents & POLLIN) {
            int n = recv(fd, buf, sizeof(buf), 0);

            if (n > (int)HDR && ((struct mISDNhead *)buf)->prim == PH_DATA_IND) {
                send_prim(fd, PH_DATA_REQ, MISDN_ID_ANY, buf + HDR, n - HDR);
                octets += n - HDR;
            }
        }
    }
    printf("B%d: echoed %ld octets of speech\n", bch, octets);
    send_prim(fd, PH_DEACTIVATE_REQ, MISDN_ID_ANY, NULL, 0);
    close(fd);
    if (mt < 0) {
        call_clear(lapd, cref);
    }
    return octets ? 0 : 1;
}

int main(int argc, char **argv)
{
    int dev = 0, seconds = 3, wait = 60, opt, base, cnt = 0, fd, ret = 1;
    int data = 0, answer = 0, bch = 0, mode;
    const char *number = NULL, *ffile = NULL, *ofile = NULL, *ppp = NULL;
    struct mISDN_devinfo di;
    struct sockaddr_mISDN a = { .family = MISDN_AF };
    uint8_t cref = 0x01;

    setvbuf(stdout, NULL, _IOLBF, 0);
    signal(SIGPIPE, SIG_IGN);
    while ((opt = getopt(argc, argv, "d:c:s:Daw:f:o:P:")) != -1) {
        switch (opt) {
        case 'd': dev = atoi(optarg); break;
        case 'c': number = optarg; break;
        case 's': seconds = atoi(optarg); break;
        case 'D': data = 1; break;
        case 'a': answer = 1; break;
        case 'w': wait = atoi(optarg); break;
        case 'f': ffile = optarg; break;
        case 'o': ofile = optarg; break;
        case 'P': ppp = optarg; break;
        default:
            fprintf(stderr, "usage: %s [-d dev] [-c number [-D] | -a "
                    "[-w seconds]] [-s seconds] [-f file] [-o file] "
                    "[-P pppd+options]\n", argv[0]);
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
    if (l2_establish(fd, 3) < 0) {
        printf("FAIL: layer 2 did not come up\n");
        return 1;
    }
    printf("OK: layer 2 established\n");
    if (!number && !answer) {
        close(fd);
        return 0;
    }

    if (answer) {
        bch = call_in(fd, wait, &cref, &data);
        cref |= 0x80;           /* the answering side's flag */
    } else {
        bch = call_out(fd, number, data);
    }
    if (!bch) {
        printf("FAIL: no call with a B channel\n");
        return 1;
    }
    if (!data && !answer) {
        ret = b_echo(dev, bch, seconds) ? 1 : 0;
        call_clear(fd, cref);
        printf(ret ? "FAIL: the echo did not match\n" :
               "OK: the echo matched\n");
    } else if (!data) {
        ret = speech_loop(dev, fd, cref, bch, 0);
        printf(ret ? "FAIL: no speech came\n" : "OK: speech echoed\n");
    } else {
        mode = ppp ? DATA_PPP : ffile ? DATA_SEND : ofile ? DATA_RECV :
               answer ? DATA_ECHO : DATA_ECHO_CHECK;
        ret = data_call(dev, fd, cref, bch, mode,
                        mode == DATA_ECHO_CHECK ? seconds : 0,
                        ffile ? ffile : ofile, ppp);
        printf(ret ? "FAIL: the data call\n" : "OK: the data call\n");
    }
    close(fd);
    return ret;
}
