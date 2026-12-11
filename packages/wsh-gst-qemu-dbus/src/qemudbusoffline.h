/*
 * The offline picture of qemudbussrc (qemudbusoffline.c): the last picture dimmed, with a line or
 * two of red text that say the VM is off.
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
 * SPDX-License-Identifier: GPL-3.0-only
 */
#ifndef QEMUDBUS_OFFLINE_H
#define QEMUDBUS_OFFLINE_H

#include <gst/video/video.h>

G_BEGIN_DECLS

/* The offline-text property's default: %n the VM's name, %t when it went away */
#define QEMUDBUS_OFFLINE_DEFAULT_TEXT "%n is off - waiting for it to start|since %t"
/* The refused-text property's default: the VM's bus refused the client (a container whose uid
 * the VM's dbus-display-uids doesn't list) */
#define QEMUDBUS_OFFLINE_REFUSED_TEXT \
  "%n: its D-Bus display refused this container|check the VM's dbus-display-uids|since %t"

/*
 * The text from format (NULL: the default): %n is name, %t the local time when (date and time),
 * %% a %; a | or a newline starts a new line (| because gst-launch's parser drops backslashes).
 * Characters the built-in font doesn't have (anything but printable ASCII) are drawn as '?'.
 */
gchar *qemudbus_offline_text (const gchar * format, const gchar * name, GDateTime * when);

/*
 * Dims the picture in frame and draws text on it: each line centred, in red, on a darker band.
 * The frame keeps its format, size and stride (rows are unpacked to ARGB and packed back, the
 * padding after each row untouched). FALSE for a format that isn't packed RGB in one plane.
 */
gboolean qemudbus_offline_draw (GstVideoFrame * frame, const gchar * text);

G_END_DECLS

#endif
