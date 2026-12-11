/*
 * SPDX-License-Identifier: GPL-3.0-only
 *
 * qemudbussrc with reconnect=true against fake buses on Unix sockets (no QEMU, no dbus-daemon):
 * its offline picture says that a VM is off when there is no bus, and that the VM's bus refused
 * the client when someone listens on the socket but doesn't let it join, as bus_join() of
 * e2e/streaming/wolf-config.py tells them apart. The text is read from the element's log line
 * "sent the offline picture (...)" (test.sh reads the same line).
 *
 *   refused-test PLUGIN SCENARIO     PLUGIN: the built libgstqemudbus.so
 *
 *   missing  no socket (ENOENT): off
 *   stale    a socket nobody listens on (ECONNREFUSED): off
 *   auth     a socket that closes the connection while authenticating: refused
 *   hello    a bus that authenticates the client, then closes the connection, as dbus-daemon
 *            does to a uid its policy doesn't admit: refused
 *   eacces   the socket's directory closed to the client (as root, the client drops to the uid
 *            65534 first): refused
 *   change   no socket, then one that refuses: off, then the picture again, refused
 *   stop     no socket: the element, waiting for the VM, stops at once (three times)
 *
 * Exit 0 when the checks pass, 77 (meson: skipped) when the scenario can't be set up here.
 */
#include <gst/gst.h>

#include <errno.h>
#include <grp.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#define LOG_MARK "sent the offline picture ("
#define OFF_TEXT " is off - waiting for it to start|since "
#define REFUSED_TEXT ": its D-Bus display refused this container|check the VM's dbus-display-uids|since "

static GMutex lock;
static GCond cond;
static GPtrArray *texts;        /* the offline pictures' texts, in order */
static int failures;

#define CHECK(cond, ...) do { \
    if (!(cond)) { \
      failures++; \
      printf ("FAIL %s:%d: ", __FILE__, __LINE__); \
      printf (__VA_ARGS__); \
      printf ("\n"); \
    } \
  } while (0)

static void
log_func (GstDebugCategory * category, GstDebugLevel level, const gchar * file,
    const gchar * function, gint line, GObject * object, GstDebugMessage * message,
    gpointer user_data)
{
  const gchar *m = gst_debug_message_get (message);
  const gchar *p = m ? strstr (m, LOG_MARK) : NULL;
  gsize n;

  if (!p)
    return;
  p += strlen (LOG_MARK);
  n = strlen (p);
  g_mutex_lock (&lock);
  g_ptr_array_add (texts, g_strndup (p, n && p[n - 1] == ')' ? n - 1 : n));
  g_cond_broadcast (&cond);
  g_mutex_unlock (&lock);
}

/* A listening Unix socket at path, or -1 */
static int
listen_on (const gchar * path)
{
  struct sockaddr_un addr = { .sun_family = AF_UNIX };
  int fd = socket (AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);

  if (fd < 0 || strlen (path) >= sizeof addr.sun_path) {
    printf ("socket %s: %s\n", path, fd < 0 ? g_strerror (errno) : "path too long");
    return -1;
  }
  strcpy (addr.sun_path, path);
  if (bind (fd, (struct sockaddr *) &addr, sizeof addr) < 0 || listen (fd, 8) < 0) {
    printf ("bind %s: %s\n", path, g_strerror (errno));
    close (fd);
    return -1;
  }
  return fd;
}

typedef enum
{
  FAKE_AUTH,                    /* closes at the first line of the authentication */
  FAKE_HELLO,                   /* authenticates, closes after BEGIN (at Hello) */
} FakeMode;

typedef struct
{
  int fd;
  FakeMode mode;
  gint stop;
  gint begun;                   /* clients that got as far as BEGIN */
  GThread *thread;
} Fake;

static void
say (int c, const gchar * line)
{
  if (write (c, line, strlen (line)) < 0)
    return;
}

/* One client: the D-Bus authentication's lines (after the client's NUL byte), as far as mode
 * goes, then the connection closed */
static void
serve (int c, Fake * f)
{
  gchar buf[256];
  gsize len = 0;

  for (;;) {
    struct pollfd p = { c, POLLIN, 0 };
    gchar ch;

    if (poll (&p, 1, 2000) <= 0 || read (c, &ch, 1) != 1)
      return;
    if (ch == '\0' || ch == '\r')
      continue;
    if (ch != '\n') {
      if (len < sizeof buf - 1)
        buf[len++] = ch;
      continue;
    }
    buf[len] = '\0';
    len = 0;
    if (f->mode == FAKE_AUTH)
      return;
    if (!strcmp (buf, "AUTH"))
      say (c, "REJECTED EXTERNAL\r\n");        /* the mechanisms, as dbus-daemon lists them */
    else if (!strcmp (buf, "AUTH EXTERNAL"))
      say (c, "DATA\r\n");      /* as dbus-daemon answers AUTH EXTERNAL without a uid */
    else if (g_str_has_prefix (buf, "AUTH EXTERNAL ") || g_str_has_prefix (buf, "DATA"))
      say (c, "OK 0123456789abcdef0123456789abcdef\r\n");
    else if (!strcmp (buf, "NEGOTIATE_UNIX_FD"))
      say (c, "AGREE_UNIX_FD\r\n");
    else if (!strcmp (buf, "BEGIN")) {
      g_atomic_int_inc (&f->begun);
      return;
    }
    else
      say (c, "ERROR\r\n");
  }
}

static gpointer
fake_thread (gpointer data)
{
  Fake *f = data;

  while (!g_atomic_int_get (&f->stop)) {
    struct pollfd p = { f->fd, POLLIN, 0 };
    int c;

    if (poll (&p, 1, 100) <= 0)
      continue;
    c = accept (f->fd, NULL, NULL);
    if (c < 0)
      continue;
    serve (c, f);
    close (c);
  }
  return NULL;
}

static Fake *
fake_start (const gchar * path, FakeMode mode)
{
  Fake *f = g_new0 (Fake, 1);

  f->mode = mode;
  f->fd = listen_on (path);
  if (f->fd < 0) {
    g_free (f);
    return NULL;
  }
  f->thread = g_thread_new ("fake-bus", fake_thread, f);
  return f;
}

static void
fake_stop (Fake * f)
{
  if (!f)
    return;
  g_atomic_int_set (&f->stop, 1);
  g_thread_join (f->thread);
  close (f->fd);
  g_free (f);
}

/* change: once the first offline picture went out, a refusing bus at the path */
static gpointer
change_thread (gpointer data)
{
  const gchar *path = data;
  gint64 until = g_get_monotonic_time () + 20 * G_TIME_SPAN_SECOND;

  g_mutex_lock (&lock);
  while (texts->len < 1 && g_cond_wait_until (&cond, &lock, until));
  g_mutex_unlock (&lock);
  return fake_start (path, FAKE_HELLO);
}

/*
 * qemudbussrc on the socket at path with reconnect=true, until it has sent n buffers (offline
 * pictures: no QEMU answers); whether it posted a warning (the bus refused it at the start)
 */
static gboolean
run (const gchar * path, guint n, gboolean * warned)
{
  GstElement *pipeline;
  GstBus *bus;
  GError *error = NULL;
  gchar *desc;
  gboolean ended = FALSE;

  *warned = FALSE;
  desc = g_strdup_printf ("qemudbussrc address=\"unix:path=%s\" reconnect=true num-buffers=%u ! "
      "fakesink sync=false", path, n);
  pipeline = gst_parse_launch (desc, &error);
  g_free (desc);
  if (!pipeline) {
    printf ("FAIL the pipeline: %s\n", error->message);
    g_error_free (error);
    failures++;
    return FALSE;
  }
  bus = gst_element_get_bus (pipeline);
  gst_element_set_state (pipeline, GST_STATE_PLAYING);
  for (;;) {
    GstMessage *msg = gst_bus_timed_pop_filtered (bus, 20 * GST_SECOND,
        GST_MESSAGE_EOS | GST_MESSAGE_ERROR | GST_MESSAGE_WARNING);
    gchar *debug = NULL;

    if (!msg) {
      printf ("FAIL no end of stream within 20 s\n");
      failures++;
      break;
    }
    if (GST_MESSAGE_TYPE (msg) == GST_MESSAGE_EOS) {
      ended = TRUE;
      gst_message_unref (msg);
      break;
    }
    if (GST_MESSAGE_TYPE (msg) == GST_MESSAGE_WARNING) {
      gst_message_parse_warning (msg, &error, &debug);
      printf ("warning: %s (%s)\n", error->message, debug ? debug : "");
      *warned = TRUE;
      g_clear_error (&error);
      g_free (debug);
      gst_message_unref (msg);
      continue;
    }
    gst_message_parse_error (msg, &error, &debug);
    printf ("FAIL error: %s (%s)\n", error->message, debug ? debug : "");
    failures++;
    g_clear_error (&error);
    g_free (debug);
    gst_message_unref (msg);
    break;
  }
  gst_element_set_state (pipeline, GST_STATE_NULL);
  gst_object_unref (bus);
  gst_object_unref (pipeline);
  return ended;
}

/*
 * stop: qemudbussrc waiting for a VM that isn't running (retrying every half second) is set to
 * NULL a few times after its offline picture; each stop must come back at once, not after a
 * retry (a stop that lost its quit hung the join for ever)
 */
static void
stop_while_waiting (const gchar * path)
{
  gchar *desc = g_strdup_printf ("qemudbussrc address=unix:path=%s reconnect=true ! "
      "fakesink sync=false", path);
  GstElement *pipeline = gst_parse_launch (desc, NULL);
  guint round;

  g_free (desc);
  for (round = 0; round < 3; round++) {
    gint64 until = g_get_monotonic_time () + 10 * G_TIME_SPAN_SECOND, t0;
    guint before;

    g_mutex_lock (&lock);
    before = texts->len;
    g_mutex_unlock (&lock);
    gst_element_set_state (pipeline, GST_STATE_PLAYING);
    g_mutex_lock (&lock);
    while (texts->len == before && g_cond_wait_until (&cond, &lock, until));
    g_mutex_unlock (&lock);
    CHECK (texts->len > before, "round %u: no offline picture", round + 1);
    /* into the retries */
    g_usleep (700 * 1000);
    t0 = g_get_monotonic_time ();
    gst_element_set_state (pipeline, GST_STATE_NULL);
    t0 = g_get_monotonic_time () - t0;
    printf ("round %u: stopped in %" G_GINT64_FORMAT " ms\n", round + 1, t0 / 1000);
    CHECK (t0 < 3 * G_TIME_SPAN_SECOND, "round %u: the stop took %" G_GINT64_FORMAT " ms",
        round + 1, t0 / 1000);
  }
  gst_object_unref (pipeline);
}

/* the text of the i-th offline picture is name + what */
static void
expect (guint i, const gchar * name, const gchar * what)
{
  gchar *want = g_strconcat (name, what, NULL);
  const gchar *got = i < texts->len ? g_ptr_array_index (texts, i) : NULL;

  CHECK (got && g_str_has_prefix (got, want), "picture %u: '%s', not '%s...'", i + 1,
      got ? got : "(none)", want);
  if (got)
    printf ("picture %u: %s\n", i + 1, got);
  g_free (want);
}

int
main (int argc, char **argv)
{
  const gchar *scenario;
  gchar *dir, *path, *registry;
  gboolean warned = FALSE;
  GError *error = NULL;
  GstPlugin *plugin;
  Fake *fake = NULL;
  int fd = -1;

  if (argc != 3) {
    fprintf (stderr, "usage: refused-test PLUGIN SCENARIO\n");
    return 2;
  }
  scenario = argv[2];
  /* line by line, so a run that meson kills still shows how far it got */
  setvbuf (stdout, NULL, _IOLBF, 0);
  dir = g_dir_make_tmp ("refused-test-XXXXXX", &error);
  if (!dir) {
    printf ("FAIL a directory: %s\n", error->message);
    return 1;
  }
  chmod (dir, 0755);
  texts = g_ptr_array_new_with_free_func (g_free);

  /* the socket (and its fake bus) before the client */
  if (!strcmp (scenario, "missing") || !strcmp (scenario, "change")
      || !strcmp (scenario, "stop")) {
    path = g_strdup_printf ("%s/100.sock", dir);
  } else if (!strcmp (scenario, "stale")) {
    path = g_strdup_printf ("%s/100.sock", dir);
    fd = listen_on (path);
    if (fd < 0)
      return 1;
    close (fd);                 /* the file stays, nobody listens: ECONNREFUSED */
    fd = -1;
  } else if (!strcmp (scenario, "auth") || !strcmp (scenario, "hello")) {
    path = g_strdup_printf ("%s/101.sock", dir);
    fake = fake_start (path, !strcmp (scenario, "auth") ? FAKE_AUTH : FAKE_HELLO);
    if (!fake)
      return 1;
  } else if (!strcmp (scenario, "eacces")) {
    gchar *inner = g_strdup_printf ("%s/run", dir);

    path = g_strdup_printf ("%s/101.sock", inner);
    mkdir (inner, 0755);
    fd = listen_on (path);      /* a bus that would let the client in, if it could reach it */
    if (fd < 0)
      return 1;
    /* closed to the client: to all but root, who drops to 65534 below (once the plugin, in a
     * build directory that may be root's alone, is loaded) */
    chmod (inner, geteuid () == 0 ? 0700 : 0);
    g_free (inner);
  } else {
    fprintf (stderr, "unknown scenario %s\n", scenario);
    return 2;
  }

  /* a registry of our own (also writable after eacces dropped root); the element's log */
  registry = g_strdup_printf ("%s/refused-test-registry-%d.bin", g_get_tmp_dir (), (int) getpid ());
  g_setenv ("GST_REGISTRY", registry, TRUE);
  gst_init (NULL, NULL);
  gst_debug_set_active (TRUE);
  gst_debug_remove_log_function (gst_debug_log_default);
  gst_debug_add_log_function (log_func, NULL, NULL);
  gst_debug_set_threshold_for_name ("qemudbussrc", GST_LEVEL_INFO);
  plugin = gst_plugin_load_file (argv[1], &error);
  if (!plugin) {
    printf ("FAIL the plugin %s: %s\n", argv[1], error->message);
    return 1;
  }
  gst_object_unref (plugin);
  if (!strcmp (scenario, "eacces")) {
    if (geteuid () == 0 && (setgroups (0, NULL) < 0 || setgid (65534) < 0 || setuid (65534) < 0)) {
      printf ("SKIP can't drop root to uid 65534 here: %s\n", g_strerror (errno));
      return 77;
    }
    if (access (path, F_OK) == 0 || errno != EACCES) {
      printf ("SKIP the directory isn't closed to uid %u here\n", (guint) geteuid ());
      return 77;
    }
  }

  if (!strcmp (scenario, "stop")) {
    stop_while_waiting (path);
    expect (0, "VM 100", OFF_TEXT);
  } else if (!strcmp (scenario, "change")) {
    GThread *t = g_thread_new ("change", change_thread, path);

    run (path, 2, &warned);
    fake = g_thread_join (t);
    CHECK (fake && g_atomic_int_get (&fake->begun) > 0,
        "no refusing bus after the first picture, or no client authenticated on it");
    expect (0, "VM 100", OFF_TEXT);
    expect (1, "VM 100", REFUSED_TEXT);
    CHECK (texts->len == 2, "%u pictures, not 2", texts->len);
  } else {
    gboolean refused = strcmp (scenario, "missing") && strcmp (scenario, "stale");

    run (path, 1, &warned);
    expect (0, refused ? "VM 101" : "VM 100", refused ? REFUSED_TEXT : OFF_TEXT);
    CHECK (texts->len == 1, "%u pictures, not 1", texts->len);
    /* hello: the bus closed the connection after authenticating the client, not before */
    CHECK (strcmp (scenario, "hello") || g_atomic_int_get (&fake->begun) > 0,
        "the client didn't get as far as BEGIN on the fake bus");
    /* a refusal is also said as the element's warning (with the qm set command), once */
    CHECK (warned == refused, "a warning: %s, expected %s", warned ? "yes" : "no",
        refused ? "yes" : "no");
  }

  fake_stop (fake);
  if (fd >= 0)
    close (fd);
  /* best effort: after eacces dropped root the directory isn't ours to clean */
  unlink (path);
  if (!strcmp (scenario, "eacces")) {
    gchar *inner = g_path_get_dirname (path);

    rmdir (inner);
    g_free (inner);
  }
  rmdir (dir);
  unlink (registry);
  g_free (registry);
  g_free (path);
  g_free (dir);
  g_ptr_array_unref (texts);
  if (failures) {
    printf ("%s: %d check(s) failed\n", scenario, failures);
    return 1;
  }
  printf ("%s: all checks passed\n", scenario);
  return 0;
}
