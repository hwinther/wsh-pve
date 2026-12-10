/*
 * SPDX-License-Identifier: GPL-3.0-only
 *
 * The offline picture of qemudbussrc (src/qemudbusoffline.c) on synthetic frames: its text from
 * the format, and the drawing on a frame of each format the element gives (BGRx .. RGB15), with
 * padded rows: the picture dimmed, red text in the middle on a darker band, the padding after
 * each row untouched. With OFFLINE_TEST_OUT=DIR it also writes the pictures as PPM files there.
 */
#include "qemudbusoffline.h"

#include <stdio.h>
#include <string.h>

static const GstVideoFormat formats[] = {
  GST_VIDEO_FORMAT_BGRx, GST_VIDEO_FORMAT_BGRA, GST_VIDEO_FORMAT_RGBx, GST_VIDEO_FORMAT_RGBA,
  GST_VIDEO_FORMAT_xRGB, GST_VIDEO_FORMAT_ARGB, GST_VIDEO_FORMAT_BGR, GST_VIDEO_FORMAT_RGB,
  GST_VIDEO_FORMAT_RGB16, GST_VIDEO_FORMAT_RGB15,
};

#define PAD_BYTE 0xab
#define DIM 90                  /* as qemudbusoffline.c */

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
unpack_row (GstVideoFrame * frame, gint y, guint8 * argb)
{
  const GstVideoFormatInfo *finfo = frame->info.finfo;

  finfo->unpack_func (finfo, GST_VIDEO_PACK_FLAG_NONE, argb, frame->data, frame->info.stride, 0,
      y, GST_VIDEO_FRAME_WIDTH (frame));
}

static void
write_ppm (const gchar * name, GstVideoFrame * frame)
{
  const gchar *dir = g_getenv ("OFFLINE_TEST_OUT");
  gint w = GST_VIDEO_FRAME_WIDTH (frame), h = GST_VIDEO_FRAME_HEIGHT (frame), x, y;
  guint8 *argb;
  gchar *path;
  FILE *f;

  if (!dir)
    return;
  path = g_strdup_printf ("%s/%s.ppm", dir, name);
  f = fopen (path, "wb");
  g_free (path);
  if (!f)
    return;
  argb = g_malloc ((gsize) w * 4);
  fprintf (f, "P6\n%d %d\n255\n", w, h);
  for (y = 0; y < h; y++) {
    unpack_row (frame, y, argb);
    for (x = 0; x < w; x++)
      fwrite (argb + x * 4 + 1, 1, 3, f);
  }
  g_free (argb);
  fclose (f);
}

static void
test_text (void)
{
  GDateTime *when = g_date_time_new_local (2026, 1, 2, 3, 4, 5);
  gchar *t;

  t = qemudbus_offline_text (NULL, "win98", when);
  CHECK (!strcmp (t, "win98 is off - waiting for it to start\nsince 2026-01-02 03:04:05"),
      "default text: '%s'", t);
  g_free (t);
  t = qemudbus_offline_text ("%n %t %% %x a|b\nc%", NULL, when);
  CHECK (!strcmp (t, "The VM 2026-01-02 03:04:05 % %x a\nb\nc%"), "placeholders: '%s'", t);
  g_free (t);
  t = qemudbus_offline_text ("%n %t", "v\xc3\xa6r\tx", NULL);
  CHECK (!strcmp (t, "v??r?x ?"), "outside the font, no time: '%s'", t);
  g_free (t);
  g_date_time_unref (when);
}

/* a frame of format filled with one colour, rows padded with PAD_BYTE */
static GstBuffer *
make_frame (GstVideoInfo * info, GstVideoFormat format, gint width, gint height)
{
  GstVideoFrame frame;
  GstBuffer *buf;
  guint8 *argb;
  gint x, y;

  gst_video_info_set_format (info, format, width, height);
  buf = gst_buffer_new_allocate (NULL, GST_VIDEO_INFO_SIZE (info), NULL);
  gst_buffer_memset (buf, 0, PAD_BYTE, GST_VIDEO_INFO_SIZE (info));
  g_assert (gst_video_frame_map (&frame, info, buf, GST_MAP_WRITE));
  argb = g_malloc ((gsize) width * 4);
  for (x = 0; x < width; x++) {
    /* a gradient across, so the dimming is checked on more than one value */
    argb[x * 4] = 0xff;
    argb[x * 4 + 1] = 200;
    argb[x * 4 + 2] = 40 + (x * 200) / width;
    argb[x * 4 + 3] = 120;
  }
  for (y = 0; y < height; y++)
    info->finfo->pack_func (info->finfo, GST_VIDEO_PACK_FLAG_NONE, argb, width * 4, frame.data,
        info->stride, GST_VIDEO_CHROMA_SITE_UNKNOWN, y, width);
  g_free (argb);
  gst_video_frame_unmap (&frame);
  return buf;
}

static void
test_format (GstVideoFormat format)
{
  const gchar *name = gst_video_format_to_string (format);
  const gint width = 321, height = 241;    /* odd sizes: padded rows for 3- and 2-byte pixels */
  GstVideoInfo info;
  GstVideoFrame frame;
  GstBuffer *buf = make_frame (&info, format, width, height);
  guint pstride = GST_VIDEO_INFO_COMP_PSTRIDE (&info, 0);
  guint stride = GST_VIDEO_INFO_PLANE_STRIDE (&info, 0);
  /* 5- and 6-bit channels: the dimmed value is rounded down to their steps */
  gint tol = pstride == 2 ? 9 : 1;
  guint8 *before = g_malloc ((gsize) width * 4), *after = g_malloc ((gsize) width * 4);
  gint x, y, red = 0, red_x0 = width, red_x1 = -1, red_y0 = height, red_y1 = -1;
  gboolean dim_ok = TRUE, pad_ok = TRUE;
  gsize size = gst_buffer_get_size (buf);

  g_assert (gst_video_frame_map (&frame, &info, buf, GST_MAP_READWRITE));
  unpack_row (&frame, 0, before);
  CHECK (qemudbus_offline_draw (&frame, "test-vm is off - waiting for it to start\n"
          "since 2026-01-02 03:04:05"), "%s: not drawn", name);
  /* the first row is far from the text: each channel dimmed to DIM/256 */
  unpack_row (&frame, 0, after);
  for (x = 0; x < width; x++) {
    gint c;

    for (c = 1; c < 4; c++)
      if (ABS ((gint) after[x * 4 + c] - (before[x * 4 + c] * DIM >> 8)) > tol)
        dim_ok = FALSE;
  }
  CHECK (dim_ok, "%s: row 0 not dimmed to %d/256 (x=0: %d,%d,%d from %d,%d,%d)", name, DIM,
      after[1], after[2], after[3], before[1], before[2], before[3]);
  for (y = 0; y < height; y++) {
    const guint8 *row = (const guint8 *) frame.data[0] + (gsize) y * stride;

    for (x = width * pstride; x < (gint) stride; x++)
      if (row[x] != PAD_BYTE)
        pad_ok = FALSE;
    unpack_row (&frame, y, after);
    for (x = 0; x < width; x++) {
      const guint8 *px = after + x * 4;

      if (px[1] >= 0xf0 && px[2] <= 0x30 && px[3] <= 0x30) {
        red++;
        red_x0 = MIN (red_x0, x);
        red_x1 = MAX (red_x1, x);
        red_y0 = MIN (red_y0, y);
        red_y1 = MAX (red_y1, y);
      }
    }
  }
  CHECK (stride > (guint) width * pstride || pstride == 4, "%s: expected padded rows", name);
  CHECK (pad_ok, "%s: the padding after a row was written", name);
  CHECK (red > 200, "%s: %d red text pixels", name, red);
  /* centred: the text's box about the middle of the picture, within it */
  CHECK (red_x0 > 0 && red_x1 < width - 1 && ABS ((red_x0 + red_x1) - width) <= 4,
      "%s: the text's columns %d..%d not centred in %d", name, red_x0, red_x1, width);
  CHECK (red_y0 > 0 && red_y1 < height - 1 && ABS ((red_y0 + red_y1) - height) <= 12,
      "%s: the text's rows %d..%d not centred in %d", name, red_y0, red_y1, height);
  /* the band behind the text: darker than the dimmed picture, just above the first line */
  unpack_row (&frame, red_y0 - 1, after);
  CHECK (after[(width / 2) * 4 + 1] < (200 * DIM >> 8) / 2,
      "%s: no darker band above the text (red %d)", name, after[(width / 2) * 4 + 1]);
  CHECK (gst_buffer_get_size (buf) == size, "%s: the buffer's size changed", name);
  write_ppm (name, &frame);
  gst_video_frame_unmap (&frame);
  gst_buffer_unref (buf);
  g_free (before);
  g_free (after);
  printf ("%s %s: %dx%d stride %u, %d red pixels in %d..%d x %d..%d\n",
      dim_ok && pad_ok && red > 200 ? "ok" : "not ok", name, width, height, stride, red,
      red_x0, red_x1, red_y0, red_y1);
}

/* the dark frame qemudbussrc sends before any picture, and a frame too small for the text */
static void
test_sizes (void)
{
  GstVideoInfo info;
  GstVideoFrame frame;
  GstBuffer *buf;
  gchar *text;
  GDateTime *when = g_date_time_new_local (2026, 1, 2, 3, 4, 5);

  gst_video_info_set_format (&info, GST_VIDEO_FORMAT_BGRx, 1024, 768);
  buf = gst_buffer_new_allocate (NULL, GST_VIDEO_INFO_SIZE (&info), NULL);
  gst_buffer_memset (buf, 0, 0, GST_VIDEO_INFO_SIZE (&info));
  g_assert (gst_video_frame_map (&frame, &info, buf, GST_MAP_READWRITE));
  text = qemudbus_offline_text (NULL, "VM 100", when);
  CHECK (qemudbus_offline_draw (&frame, text), "1024x768 dark frame not drawn");
  write_ppm ("dark-1024x768", &frame);
  gst_video_frame_unmap (&frame);
  gst_buffer_unref (buf);

  buf = make_frame (&info, GST_VIDEO_FORMAT_BGRx, 640, 480);
  g_assert (gst_video_frame_map (&frame, &info, buf, GST_MAP_READWRITE));
  CHECK (qemudbus_offline_draw (&frame, text), "640x480 not drawn");
  write_ppm ("bgrx-640x480", &frame);
  gst_video_frame_unmap (&frame);
  gst_buffer_unref (buf);

  buf = make_frame (&info, GST_VIDEO_FORMAT_RGB, 9, 5);
  g_assert (gst_video_frame_map (&frame, &info, buf, GST_MAP_READWRITE));
  CHECK (qemudbus_offline_draw (&frame, text), "9x5 not drawn (what fits)");
  CHECK (qemudbus_offline_draw (&frame, ""), "9x5 without text");
  gst_video_frame_unmap (&frame);
  gst_buffer_unref (buf);
  g_free (text);

  gst_video_info_set_format (&info, GST_VIDEO_FORMAT_I420, 64, 64);
  buf = gst_buffer_new_allocate (NULL, GST_VIDEO_INFO_SIZE (&info), NULL);
  g_assert (gst_video_frame_map (&frame, &info, buf, GST_MAP_READWRITE));
  CHECK (!qemudbus_offline_draw (&frame, "x"), "I420 (planar YUV) taken");
  gst_video_frame_unmap (&frame);
  gst_buffer_unref (buf);
  g_date_time_unref (when);
}

int
main (int argc, char **argv)
{
  guint i;

  gst_init (&argc, &argv);
  test_text ();
  for (i = 0; i < G_N_ELEMENTS (formats); i++)
    test_format (formats[i]);
  test_sizes ();
  if (failures) {
    printf ("%d checks failed\n", failures);
    return 1;
  }
  printf ("all checks passed\n");
  return 0;
}
