/*
 * The connection to QEMU's D-Bus display shared by the qemudbus elements (qemudbus.h).
 *
 * How QEMU sets up a listener (ui/dbus-console.c, audio/dbusaudio.c): the client calls
 * RegisterListener(h) on Console_<n> (RegisterOutListener(h) on Audio) with one end of a socket
 * pair. QEMU replies (the console does it first, the audio afterwards), then makes a D-Bus server
 * connection on that socket and authenticates it synchronously, then creates proxies of the
 * listener object, which read its properties synchronously ("Interfaces": which optional
 * interfaces the listener has). QEMU's main loop is blocked through all of that, so our end of
 * the socket must authenticate and answer on a main loop of its own while the call is open: the
 * connection is made asynchronously, with message processing held back until the listener
 * object is registered, and the Register call is asynchronous too.
 *
 * Copyright 2026 WsHosting ENK. License: GPL-3 (see debian/copyright).
 */
#include "qemudbus.h"

#include <errno.h>
#include <gio/gunixfdlist.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

struct _QemuDBusPeer
{
  QemuDBusPeerConfig config;    /* the strings are copies */
  gchar *address, *object_path, *interface, *method, *listener_path;
  GDBusInterfaceInfo **interfaces;

  GMainContext *context;
  GMainLoop *loop;
  GThread *thread;
  GCancellable *cancellable;

  GDBusConnection *bus;
  GDBusConnection *conn;        /* the peer connection QEMU calls us on */
  gchar *vm_name;               /* org.qemu.Display1.VM's Name, read at the setup */
  GArray *registrations;
  gulong closed_handler;
  GSource *timeout;

  GMutex lock;
  GCond cond;
  gboolean done;
  GError *error;
};

gchar *
qemudbus_resolve_address (const gchar * address, gint vmid)
{
  if (address && *address)
    return g_strdup (address);
  if (vmid >= 0)
    return g_strdup_printf (QEMUDBUS_VM_ADDRESS_FMT, vmid);
  return NULL;
}

guint
qemudbus_host_uid (void)
{
  uid_t uid = geteuid ();
  gchar *map = NULL;
  gchar **lines;
  guint i, host = uid;

  /* "inside outside count" per line; no file (no user namespaces): the uid is the host's */
  if (!g_file_get_contents ("/proc/self/uid_map", &map, NULL, NULL))
    return uid;
  lines = g_strsplit (map, "\n", -1);
  for (i = 0; lines[i]; i++) {
    guint64 inside, outside, count;

    if (sscanf (lines[i], "%" G_GUINT64_FORMAT " %" G_GUINT64_FORMAT " %" G_GUINT64_FORMAT,
            &inside, &outside, &count) == 3 && uid >= inside && uid - inside < count) {
      host = (guint) (outside + (uid - inside));
      break;
    }
  }
  g_strfreev (lines);
  g_free (map);
  return host;
}

/*
 * The bus wouldn't have us: the socket's directory is closed to our uid (EACCES), or the bus
 * didn't let us join once the socket was connected: it closed the connection or rejected us
 * while authenticating, or right after (dbus-daemon drops a client whose uid its policy doesn't
 * admit after authenticating it: GLib then says only "The connection is closed"). The same
 * classes as bus_join() of e2e/streaming/wolf-config.py, where no socket or nobody listening on it
 * (ENOENT, ECONNREFUSED) is a VM that isn't running. Replaces *error with
 * one that says so, with the uid the bus sees (the host's, from a container) and qemu-server's
 * option that admits it. G_IO_ERROR_PERMISSION_DENIED (qemudbus_error_is_refused).
 */
static void
refused_error (GError ** error, const gchar * address)
{
  GError *orig;
  const gchar *base;
  gchar *vmid = NULL;
  guint uid = qemudbus_host_uid ();

  if (!error || !*error)
    return;
  orig = *error;
  /* qemu-server's socket: /run/wsh-dbus-display/<vmid>.sock (or bind-mounted elsewhere) */
  base = strrchr (address, '/');
  if (base && g_str_has_suffix (base, ".sock") && strlen (base) > 6) {
    gsize n = strlen (base + 1) - 5;

    vmid = g_strndup (base + 1, n);
    if (strspn (vmid, "0123456789") != n)
      g_clear_pointer (&vmid, g_free);
  }
  *error = g_error_new (G_IO_ERROR, G_IO_ERROR_PERMISSION_DENIED,
      "the VM's D-Bus display bus refused this client (%s): uid %u, as the node sees it, may not "
      "use it. Add it to the VM's dbus-display-uids on the node (qm set %s --dbus-display-uids "
      "%u, then restart the VM; uids are separated by ';'), or run the client as root or a "
      "member of wsh-display on the node", orig->message, uid, vmid ? vmid : "<vmid>", uid);
  g_error_free (orig);
  g_free (vmid);
}

gboolean
qemudbus_error_is_refused (const GError * error)
{
  return g_error_matches (error, G_IO_ERROR, G_IO_ERROR_PERMISSION_DENIED);
}

GDBusConnection *
qemudbus_connect (const gchar * address, guint timeout_ms, GCancellable * cancellable,
    GError ** error)
{
  GDBusConnection *bus;
  GIOStream *stream;
  GError *err = NULL;
  gchar *guid = NULL;
  gboolean first = TRUE;
  gint64 deadline = g_get_monotonic_time () + (gint64) timeout_ms * 1000;

  /* the socket first, then the bus on it, so that a refusal can be told from a VM that isn't
   * running: no socket or nobody on it (not found, connection refused) is the latter */
  stream = g_dbus_address_get_stream_sync (address, &guid, cancellable, &err);
  if (!stream) {
    if (g_error_matches (err, G_IO_ERROR, G_IO_ERROR_PERMISSION_DENIED))
      refused_error (&err, address);
    g_propagate_error (error, err);
    return NULL;
  }
  /* CROSS_NAMESPACE: AUTH EXTERNAL without a uid, so the bus takes the one the kernel gives it.
   * In an unprivileged container the uid we see (0) isn't the one the bus sees (100000). */
  bus = g_dbus_connection_new_sync (stream, guid,
      G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT |
      G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION |
      G_DBUS_CONNECTION_FLAGS_CROSS_NAMESPACE, NULL, cancellable, &err);
  g_object_unref (stream);
  g_free (guid);
  if (!bus) {
    /* someone listens on the socket but didn't let us join: closed or rejected while
     * authenticating (GLib: "Unexpected lack of content trying to read a line", or an
     * unexpected answer) or at Hello ("The connection is closed") */
    if (err->domain == G_IO_ERROR && err->code != G_IO_ERROR_CANCELLED
        && err->code != G_IO_ERROR_TIMED_OUT)
      refused_error (&err, address);
    g_propagate_error (error, err);
    return NULL;
  }
  /* QEMU may still be starting (qemu-server starts the bus first) */
  for (;;) {
    GVariant *reply;
    gboolean owned = FALSE;

    reply = g_dbus_connection_call_sync (bus, "org.freedesktop.DBus", "/org/freedesktop/DBus",
        "org.freedesktop.DBus", "NameHasOwner", g_variant_new ("(s)", QEMUDBUS_NAME),
        G_VARIANT_TYPE ("(b)"), G_DBUS_CALL_FLAGS_NONE, -1, cancellable, &err);
    if (!reply) {
      /* closed at once, before the bus answered anything: it dropped us after Hello */
      if (first && g_error_matches (err, G_IO_ERROR, G_IO_ERROR_CLOSED))
        refused_error (&err, address);
      g_propagate_error (error, err);
      g_object_unref (bus);
      return NULL;
    }
    first = FALSE;
    g_variant_get (reply, "(b)", &owned);
    g_variant_unref (reply);
    if (owned)
      return bus;
    if (g_get_monotonic_time () > deadline) {
      g_set_error (error, G_IO_ERROR, G_IO_ERROR_TIMED_OUT,
          "nobody owns %s on %s (is the VM running with -display dbus?)", QEMUDBUS_NAME, address);
      g_object_unref (bus);
      return NULL;
    }
    if (g_cancellable_set_error_if_cancelled (cancellable, error)) {
      g_object_unref (bus);
      return NULL;
    }
    g_usleep (100 * 1000);
  }
}

/* The outcome of the setup, once: start() waits for it */
static void
peer_finish (QemuDBusPeer * peer, GError * error)
{
  g_mutex_lock (&peer->lock);
  if (!peer->done) {
    peer->done = TRUE;
    peer->error = error;
    error = NULL;
  }
  g_cond_broadcast (&peer->cond);
  g_mutex_unlock (&peer->lock);
  g_clear_error (&error);
}

static void
peer_closed (GDBusConnection * conn, gboolean remote_peer_vanished, GError * error,
    gpointer user_data)
{
  QemuDBusPeer *peer = user_data;

  peer_finish (peer, g_error_new (G_IO_ERROR, G_IO_ERROR_CLOSED,
          "QEMU closed the listener's connection"));
  if (peer->config.closed)
    peer->config.closed (peer->config.user_data);
}

static void
peer_connected (GObject * source, GAsyncResult * res, gpointer user_data)
{
  QemuDBusPeer *peer = user_data;
  GError *error = NULL;
  GDBusConnection *conn = g_dbus_connection_new_finish (res, &error);
  guint i;

  if (!conn) {
    if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
      g_prefix_error (&error, "the listener's connection: ");
    peer_finish (peer, error);
    return;
  }
  peer->conn = conn;
  for (i = 0; peer->interfaces[i]; i++) {
    guint id = g_dbus_connection_register_object (conn, peer->listener_path,
        peer->interfaces[i], peer->config.vtable, peer->config.user_data, NULL, &error);

    if (!id) {
      peer_finish (peer, error);
      return;
    }
    g_array_append_val (peer->registrations, id);
  }
  peer->closed_handler = g_signal_connect (conn, "closed", G_CALLBACK (peer_closed), peer);
  /* QEMU's calls (the properties first) are answered from here on */
  g_dbus_connection_start_message_processing (conn);
  peer_finish (peer, NULL);
}

static void
peer_registered (GObject * source, GAsyncResult * res, gpointer user_data)
{
  QemuDBusPeer *peer = user_data;
  GError *error = NULL;
  GVariant *reply;

  reply = g_dbus_connection_call_with_unix_fd_list_finish (G_DBUS_CONNECTION (source), NULL,
      res, &error);
  if (reply) {
    g_variant_unref (reply);
    return;
  }
  /* QEMU refused (no such console, no -audiodev dbus): it won't connect */
  if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
    g_prefix_error (&error, "%s on %s: ", peer->method, peer->object_path);
  peer_finish (peer, error);
}

static gboolean
peer_timed_out (gpointer user_data)
{
  QemuDBusPeer *peer = user_data;

  peer_finish (peer, g_error_new (G_IO_ERROR, G_IO_ERROR_TIMED_OUT,
          "QEMU didn't set up the listener within %u ms", peer->config.timeout_ms));
  return G_SOURCE_REMOVE;
}

/* org.qemu.Display1.VM's Name on the bus (QEMU's -name: qemu-server gives it the VM's name), or
 * NULL; on the peer's thread */
static gchar *
read_vm_name (GDBusConnection * bus, GCancellable * cancellable)
{
  GVariant *reply, *value;
  gchar *name = NULL;

  reply = g_dbus_connection_call_sync (bus, QEMUDBUS_NAME, "/org/qemu/Display1/VM",
      "org.freedesktop.DBus.Properties", "Get", g_variant_new ("(ss)", "org.qemu.Display1.VM",
          "Name"), G_VARIANT_TYPE ("(v)"), G_DBUS_CALL_FLAGS_NONE, 1000, cancellable, NULL);
  if (!reply)
    return NULL;
  g_variant_get (reply, "(v)", &value);
  if (g_variant_is_of_type (value, G_VARIANT_TYPE_STRING) && *g_variant_get_string (value, NULL))
    name = g_variant_dup_string (value, NULL);
  g_variant_unref (value);
  g_variant_unref (reply);
  return name;
}

/* On the peer's thread, its context the thread's default */
static void
peer_setup (QemuDBusPeer * peer)
{
  GError *error = NULL;
  GSocket *sock;
  GSocketConnection *stream;
  GUnixFDList *fds;
  int sv[2];

  peer->bus = qemudbus_connect (peer->address, peer->config.timeout_ms, peer->cancellable,
      &error);
  if (!peer->bus) {
    peer_finish (peer, error);
    return;
  }
  peer->vm_name = read_vm_name (peer->bus, peer->cancellable);
  if (socketpair (AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, sv) < 0) {
    peer_finish (peer, g_error_new (G_IO_ERROR, g_io_error_from_errno (errno),
            "socketpair: %s", g_strerror (errno)));
    return;
  }
  sock = g_socket_new_from_fd (sv[0], &error);
  if (!sock) {
    close (sv[0]);
    close (sv[1]);
    peer_finish (peer, error);
    return;
  }
  stream = g_socket_connection_factory_create_connection (sock);
  g_object_unref (sock);
  /* QEMU authenticates this end as the bus does the other (CROSS_NAMESPACE: see qemudbus_connect) */
  g_dbus_connection_new (G_IO_STREAM (stream), NULL,
      G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT |
      G_DBUS_CONNECTION_FLAGS_DELAY_MESSAGE_PROCESSING |
      G_DBUS_CONNECTION_FLAGS_CROSS_NAMESPACE, NULL, peer->cancellable,
      peer_connected, peer);
  g_object_unref (stream);

  fds = g_unix_fd_list_new_from_array (&sv[1], 1);      /* takes the fd */
  g_dbus_connection_call_with_unix_fd_list (peer->bus, QEMUDBUS_NAME, peer->object_path,
      peer->interface, peer->method, g_variant_new ("(h)", 0), NULL, G_DBUS_CALL_FLAGS_NONE,
      -1, fds, peer->cancellable, peer_registered, peer);
  g_object_unref (fds);

  peer->timeout = g_timeout_source_new (peer->config.timeout_ms);
  g_source_set_callback (peer->timeout, peer_timed_out, peer, NULL);
  g_source_attach (peer->timeout, peer->context);
}

static gpointer
peer_thread (gpointer data)
{
  QemuDBusPeer *peer = data;
  guint i;

  g_main_context_push_thread_default (peer->context);
  peer_setup (peer);
  g_main_loop_run (peer->loop);

  /* Teardown on this thread, so no handler of ours runs after it */
  if (peer->timeout) {
    g_source_destroy (peer->timeout);
    g_source_unref (peer->timeout);
  }
  if (peer->conn) {
    if (peer->closed_handler)
      g_signal_handler_disconnect (peer->conn, peer->closed_handler);
    for (i = 0; i < peer->registrations->len; i++)
      g_dbus_connection_unregister_object (peer->conn,
          g_array_index (peer->registrations, guint, i));
    g_dbus_connection_close_sync (peer->conn, NULL, NULL);
    g_clear_object (&peer->conn);
  }
  if (peer->bus) {
    g_dbus_connection_close_sync (peer->bus, NULL, NULL);
    g_clear_object (&peer->bus);
  }
  while (g_main_context_iteration (peer->context, FALSE));
  g_main_context_pop_thread_default (peer->context);
  return NULL;
}

QemuDBusPeer *
qemudbus_peer_start (const QemuDBusPeerConfig * config, GError ** error)
{
  QemuDBusPeer *peer = g_new0 (QemuDBusPeer, 1);
  guint n = 0;

  peer->config = *config;
  peer->address = g_strdup (config->address);
  peer->object_path = g_strdup (config->object_path);
  peer->interface = g_strdup (config->interface);
  peer->method = g_strdup (config->method);
  peer->listener_path = g_strdup (config->listener_path);
  while (config->listener_interfaces[n])
    n++;
  peer->interfaces = g_new0 (GDBusInterfaceInfo *, n + 1);
  for (n = 0; config->listener_interfaces[n]; n++)
    peer->interfaces[n] = g_dbus_interface_info_ref (config->listener_interfaces[n]);
  peer->registrations = g_array_new (FALSE, FALSE, sizeof (guint));
  peer->context = g_main_context_new ();
  peer->loop = g_main_loop_new (peer->context, FALSE);
  peer->cancellable = g_cancellable_new ();
  g_mutex_init (&peer->lock);
  g_cond_init (&peer->cond);

  peer->thread = g_thread_new ("qemudbus", peer_thread, peer);
  g_mutex_lock (&peer->lock);
  while (!peer->done)
    g_cond_wait (&peer->cond, &peer->lock);
  g_mutex_unlock (&peer->lock);
  if (peer->error) {
    g_propagate_error (error, peer->error);
    peer->error = NULL;
    qemudbus_peer_stop (peer);
    return NULL;
  }
  return peer;
}

const gchar *
qemudbus_peer_vm_name (QemuDBusPeer * peer)
{
  return peer ? peer->vm_name : NULL;
}

static gboolean
peer_quit (gpointer user_data)
{
  g_main_loop_quit (user_data);
  return G_SOURCE_REMOVE;
}

void
qemudbus_peer_stop (QemuDBusPeer * peer)
{
  GSource *quit;
  guint i;

  if (!peer)
    return;
  g_cancellable_cancel (peer->cancellable);
  /* the quit goes through the peer's context: when the setup failed at once (no socket), the
   * thread may not have entered g_main_loop_run() yet, and a g_main_loop_quit() from here would
   * be lost (the loop then runs for ever and the join never returns) */
  quit = g_idle_source_new ();
  g_source_set_callback (quit, peer_quit, peer->loop, NULL);
  g_source_attach (quit, peer->context);
  g_source_unref (quit);
  g_thread_join (peer->thread);

  g_main_loop_unref (peer->loop);
  g_main_context_unref (peer->context);
  g_object_unref (peer->cancellable);
  g_array_unref (peer->registrations);
  for (i = 0; peer->interfaces[i]; i++)
    g_dbus_interface_info_unref (peer->interfaces[i]);
  g_free (peer->interfaces);
  g_free (peer->address);
  g_free (peer->object_path);
  g_free (peer->interface);
  g_free (peer->method);
  g_free (peer->listener_path);
  g_free (peer->vm_name);
  g_clear_error (&peer->error);
  g_mutex_clear (&peer->lock);
  g_cond_clear (&peer->cond);
  g_free (peer);
}
