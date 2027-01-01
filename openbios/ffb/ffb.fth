\ SPDX-License-Identifier: MIT
\ Copyright (c) 2026 Hans Christian Winther-Sorensen
\
\ FCode for QEMU's Sun FFB (Creator3D), written from the open drivers' view
\ of the card (NetBSD ffb.c and ffbreg.h, OpenBSD creator.c, Linux ffb.c):
\ the node with its register sets in the order the drivers index them and
\ the properties they read, and a console drawn by the FBC (rectangle fill,
\ copy and the FONT register) in 24 bit colour, black on white.
\
\ The video mode the card starts in is three placeholders, 5a5a5a01
\ (width), 5a5a5a02 (height) and 5a5a5a03 (refresh, Hz), that QEMU fills
\ in when it loads the image; it sets the card's DAC up for that mode at
\ reset, as the card's own PROM does.

fcode-version2
hex

" SUNW,ffb" device-name
" display" device-type
" SUNW,501-4788" model

5a5a5a01 constant /width
5a5a5a02 constant /height
5a5a5a03 constant /v-freq

\ One register set: ( offset size -- ) under this UPA port's space,
\ two address cells and two size cells as in the sun4u root.
: reg,  ( adr len offset size -- adr' len' )
   >r my-address + my-space encode-phys encode+
   0 encode-int encode+  r> encode-int encode+
;
0 0 encode-bytes
   00000000  00800000 reg,   \ 0  prom, strapping, dac, fbc, kernel regs
   00400000  00002000 reg,   \ 1  dac
   00600000  00002000 reg,   \ 2  fbc
   01000000  00400000 reg,   \ 3  dfb8r
   01400000  00400000 reg,   \ 4  dfb8g
   01800000  00400000 reg,   \ 5  dfb8b
   01c00000  00400000 reg,   \ 6  dfb8x
   02000000  01000000 reg,   \ 7  dfb24
   03000000  01000000 reg,   \ 8  dfb32
   04000000  00400000 reg,   \ 9  sfb8r
   04400000  00400000 reg,   \ 10 sfb8g
   04800000  00400000 reg,   \ 11 sfb8b
   04c00000  00400000 reg,   \ 12 sfb8x
   05000000  01000000 reg,   \ 13 sfb32
   06000000  02000000 reg,   \ 14 sfb64
   09000000  00800000 reg,   \ 15 dfb422a
   09800000  00800000 reg,   \ 16 to 23: views that the drivers do not use
   0a000000  01000000 reg,
   0b000000  00800000 reg,
   0b800000  00800000 reg,
   0c000000  00400000 reg,
   0c800000  00800000 reg,
   0d000000  00800000 reg,
   0d800000  00800000 reg,
" reg" property

\ The UPA port: Solaris's root nexus names the node and routes its
\ interrupt by it, and faults on a node with upa-portid and no interrupts.
my-space 1 rshift 1f and encode-int " upa-portid" property
5 encode-int " interrupts" property
0 0 encode-bytes " upa-interrupt-slave" property
33 encode-int " board_type" property     \ FFB2+, double buffered, Z buffer
\ These and the interrupt as LEMU has them (machines/ultra2/ffb/ffb.fs), from a
\ real card, a 501-4788 in an Ultra 60
1 encode-int " ramdac_rev" property
3241906d encode-int " fbc_reg_id" property
0 encode-int " monitor_mode" property
" ISO8859-1" encode-string " character-set" property
/width encode-int " width" property
/height encode-int " height" property
/width encode-int " awidth" property
/v-freq encode-int " v_freq" property
d# 32 encode-int " depth" property
d# 8192 encode-int " linebytes" property

\ ---- the FBC -------------------------------------------------------------

-1 value fbc
: map-fbc  ( -- )
   my-address 00600000 + my-space 2000 " map-in" $call-parent to fbc
;
: fbc!  ( val offset -- )  fbc + rl!  ;
: fbc@  ( offset -- val )  fbc + rl@  ;
: fbc-idle  ( -- )  begin  900 fbc@ 03000000 and 0=  until  ;

00ffffff constant white
00000000 constant black
: inverted?  ( -- flag )  inverse? inverse-screen? xor  ;
: fg-color  ( -- color )  inverted? if  white  else  black  then  ;
: bg-color  ( -- color )  inverted? if  black  else  white  then  ;

\ What the console changes in the FBC, put back when it is done. A driver
\ sets these once and keeps them in a cache of its own (Linux's ffb writes
\ PPC, FBC, PMASK and FONTINC when it takes the card over and ROP, FG and
\ BG only when its cached value changes), but the OS can still print
\ through this console after that: Linux's early console does until fbcon
\ starts. Linux then drew its text with the console's last raster op, the
\ cursor's invert, and every glyph came out as a white cell.
0 value saved-ppc
0 value saved-fg
0 value saved-bg
0 value saved-fbc
0 value saved-rop
0 value saved-pmask
0 value saved-drawop
0 value saved-fontinc
: fbc-save  ( -- )
   200 fbc@ to saved-ppc   208 fbc@ to saved-fg   20c fbc@ to saved-bg
   254 fbc@ to saved-fbc   258 fbc@ to saved-rop  290 fbc@ to saved-pmask
   300 fbc@ to saved-drawop  31c fbc@ to saved-fontinc
;
: ffb-2d-done  ( -- )
   saved-ppc 200 fbc!   saved-fg 208 fbc!   saved-bg 20c fbc!
   saved-fbc 254 fbc!   saved-rop 258 fbc!  saved-pmask 290 fbc!
   saved-drawop 300 fbc!  saved-fontinc 31c fbc!
;

\ The pixel processor set for 2D work: no clip, blend, pattern or depth
\ cue, constant colour, the X byte (the window ID) left alone. Each
\ drawing method ends with ffb-2d-done.
: ffb-2d  ( -- )
   fbc-idle  fbc-save
   041a03 200 fbc!                 \ ppc: ace, dce, vce off, tbe opaque, cs const
   2000707f 254 fbc!               \ fbc: buffer A, x off, rgb on
   ffffffff 290 fbc!               \ pmask
   00010000 31c fbc!               \ fontinc: next line
;

\ ( color x y w h -- ) fill with the raster op last set
: rect  ( color x y w h -- )
   >r >r  rot 208 fbc!  060 fbc!  064 fbc!  r> r>  070 fbc!  074 fbc!
;
: fill-rect  ( color x y w h -- )  83 258 fbc!  8 300 fbc!  rect  ;
: invert-rect  ( x y w h -- )
   >r >r >r >r  0 r> r> r> r>  8a 258 fbc!  8 300 fbc!  rect
;

\ ( sx sy dx dy w h -- ) copy a rectangle, overlapping or not (VSCROLL)
: copy-rect  ( sx sy dx dy w h -- )
   83 258 fbc!  0b 300 fbc!
   >r >r  068 fbc!  06c fbc!  060 fbc!  064 fbc!  r> r>  070 fbc!  074 fbc!
;

\ ---- the console -------------------------------------------------------

: char-x  ( column -- x )  char-width * window-left +  ;
: line-y  ( line -- y )  char-height * window-top +  ;
: cursor-xy  ( -- x y )  column# char-x  line# line-y  ;
: text-width  ( -- w )  #columns char-width *  ;

\ The font's layout, taken at install time so that it holds under OpenBoot
\ and OpenBIOS alike: the bytes of one glyph line (OpenBoot's fontbytes,
\ which OpenBIOS uses for the bytes of a whole glyph), and the lines a
\ glyph has (OpenBIOS's char-height adds blank lines between text lines).
0 value glyph-linebytes
0 value glyph-lines
: font-layout  ( -- )
   char-width 7 + 3 rshift to glyph-linebytes
   42 >font 41 >font -  glyph-linebytes /  char-height min  to glyph-lines
;

\ One glyph line in the top bits of a word
: glyph-line  ( adr -- u )
   0  glyph-linebytes 0 do  8 lshift  over i + c@ or  loop  nip
   4 glyph-linebytes - 8 * lshift
;
: ffb-draw-character  ( char -- )
   ffb-2d
   83 258 fbc!  fg-color 208 fbc!  bg-color 20c fbc!
   cursor-xy  10 lshift or  314 fbc!  char-width 318 fbc!
   >font  char-height 0 do
      i glyph-lines < if  dup glyph-line  else  0  then  320 fbc!
      glyph-linebytes +
   loop  drop  ffb-2d-done
;
: ffb-toggle-cursor  ( -- )
   ffb-2d  cursor-xy char-width char-height invert-rect  ffb-2d-done
;
: ffb-erase-screen  ( -- )
   ffb-2d  bg-color 0 0 screen-width screen-height fill-rect  ffb-2d-done
;
: ffb-invert-screen  ( -- )
   ffb-2d  0 0 screen-width screen-height invert-rect  ffb-2d-done
;
: ffb-blink-screen  ( -- )  ffb-invert-screen ffb-invert-screen  ;
: ffb-reset-screen  ( -- )  ;

\ ( n -- ) characters right of the cursor move right by n, blanks at the cursor
: ffb-insert-characters  ( n -- )
   ffb-2d  #columns column# - min  dup 0> if
      >r  cursor-xy                     ( x y )
      over r@ char-width * + over       ( x y x' y )
      #columns column# - r@ - char-width *  char-height  copy-rect
      bg-color cursor-xy r> char-width * char-height fill-rect
   else  drop  then  ffb-2d-done
;
\ ( n -- ) n characters at the cursor go, the rest move left, blanks at the end
: ffb-delete-characters  ( n -- )
   ffb-2d  #columns column# - min  dup 0> if
      >r  cursor-xy  over r@ char-width * + over  2swap  ( x' y x y )
      #columns column# - r@ - char-width *  char-height  copy-rect
      bg-color  #columns r@ - char-x  line# line-y
      r> char-width *  char-height  fill-rect
   else  drop  then  ffb-2d-done
;
\ ( n -- ) lines from the cursor's move down by n, blank lines at the cursor
: ffb-insert-lines  ( n -- )
   ffb-2d  #lines line# - min  dup 0> if
      >r  window-left line# line-y  window-left line# r@ + line-y
      text-width  #lines line# - r@ - char-height *  copy-rect
      bg-color window-left line# line-y text-width r> char-height * fill-rect
   else  drop  then  ffb-2d-done
;
\ ( n -- ) n lines at the cursor go, the rest move up, blank lines at the end
: ffb-delete-lines  ( n -- )
   ffb-2d  #lines line# - min  dup 0> if
      >r  window-left line# r@ + line-y  window-left line# line-y
      text-width  #lines line# - r@ - char-height *  copy-rect
      bg-color window-left #lines r@ - line-y text-width r> char-height *
      fill-rect
   else  drop  then  ffb-2d-done
;
\ ( line# adr width height -- ) a one bit image, rows of width/8 bytes
0 value logo-x
0 value logo-w
: ffb-draw-logo  ( line# adr width height -- )
   ffb-2d
   83 258 fbc!  fg-color 208 fbc!  bg-color 20c fbc!
   >r to logo-w  swap line-y                     ( adr y )  ( r: height )
   r> 0 do                                       ( adr y )
      logo-w 0 do                                ( adr y )
         dup 10 lshift  window-left i + or  314 fbc!
         logo-w i - 20 min  318 fbc!
         over i 8 / + 0
         4 0 do  8 lshift  over i + c@ or  loop  nip  320 fbc!
      20 +loop
      1+  swap logo-w 8 / + swap
   loop  2drop  ffb-2d-done
;

\ ---- the colour map -------------------------------------------------------

\ IEEE 1275's colour map methods of a display. The console draws in 24-bit
\ colour and the card's colour tables are for X, so the entries are only
\ kept for color@; GRUB sets its 16 text colours with color! and reported
\ each as "call-method color! failed" without it.
d# 256 4 * buffer: ffb-cmap
external
: color!  ( r g b c# -- )
   >r  rot 10 lshift  rot 8 lshift or or  r> ff and 4 * ffb-cmap + l!
;
: color@  ( c# -- r g b )
   ff and 4 * ffb-cmap + l@
   dup 10 rshift ff and  over 8 rshift ff and  rot ff and
;
headerless

\ ---- install -------------------------------------------------------------

-1 value fb
: ffb-install  ( -- )
   fbc -1 = if  map-fbc  then
   fb -1 = if
      my-address 01000000 + my-space 00400000 " map-in" $call-parent to fb
   then
   fb to frame-buffer-adr
   default-font set-font
   font-layout
   /width /height d# 80 d# 34 fb8-install
   ['] ffb-draw-character    to draw-character
   ['] ffb-toggle-cursor     to toggle-cursor
   ['] ffb-erase-screen      to erase-screen
   ['] ffb-invert-screen     to invert-screen
   ['] ffb-blink-screen      to blink-screen
   ['] ffb-reset-screen      to reset-screen
   ['] ffb-insert-characters to insert-characters
   ['] ffb-delete-characters to delete-characters
   ['] ffb-insert-lines      to insert-lines
   ['] ffb-delete-lines      to delete-lines
   ['] ffb-draw-logo         to draw-logo
   ffb-erase-screen
;
: ffb-remove  ( -- )  ;
' ffb-install is-install
' ffb-remove is-remove

fcode-end
