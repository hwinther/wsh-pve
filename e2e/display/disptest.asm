; DISPTEST.COM: the DOS side of the x86 display matrix (e2e/display/display_matrix.py). Sets the
; display modes a DOS program uses, one after the other, draws the same 16 colour bars in each and
; waits for the harness, which takes a screendump and a VNC frame of each, then powers the machine
; off through ACPI:
;
;   text      mode 03h (80x25 text, 720x400): every cell a full block (DBh), the foreground colour
;             of column c is c / 5, so 16 bars of 5 cells (45 pixels) in the 16 CGA colours
;   mode13    mode 13h (320x200, 256 colours): 16 bars of 20 pixels, palette indices 0-15 (the BIOS's
;             default palette: the CGA colours)
;   vbe       VBE 4F00h: the version, the video memory and the mode list (one line, no screen)
;   vbeXXXX   VBE modes 101h (640x480x8), 111h (640x480x16), 114h (800x600x16) and 117h
;             (1024x768x16), set without the linear frame buffer bit: 16 bars of width/16 pixels,
;             8 bpp in palette indices 0-15, 16 bpp in the CGA colours as 5:6:5, drawn through
;             window A in bank 0 only (the first 64K: at least the top 32 lines; real mode can't
;             reach a linear frame buffer above 1 MB)
;
; Each phase prints one line on COM1, `DISPTEST phase=<name> ... ready`, then waits (up to about
; 60 s) for any byte on COM1: the harness answers once it has its pictures. Numbers in the lines are
; hex. Nothing is printed on the screen (output goes to the UART only), so the bars stay clean.
;
; Build: nasm -f bin -o DISPTEST.COM disptest.asm (Debian's nasm). Own code, no libraries.

        cpu     386
        org     100h

READY_TICKS     equ     1092                    ; ~60 s of BIOS ticks (18.2 Hz)
TX_TICKS        equ     182                     ; ~10 s for THRE before a byte is given up

%define C565(r, g, b) ((((r) >> 3) << 11) | (((g) >> 2) << 5) | ((b) >> 3))

start:
        cld
        push    es
        mov     ax, 40h
        mov     es, ax
        mov     ax, [es:0]                      ; BIOS data area: COM1's port, 0 if none
        mov     [com1], ax
        pop     es
        mov     si, msg_hello
        call    sputs

        ; text: mode 03h, cursor off, the bars
        mov     ax, 0003h
        int     10h
        mov     ah, 01h
        mov     cx, 2000h                       ; cursor start line bit 5: no cursor
        int     10h
        call    text_bars
        mov     si, msg_text
        call    sputs
        call    ready

        ; mode 13h
        mov     ax, 0013h
        int     10h
        call    bars13
        mov     si, msg_m13
        call    sputs
        call    ready

        call    vbe_info

        mov     bx, 0101h
        call    vbe_phase
        mov     bx, 0111h
        call    vbe_phase
        mov     bx, 0114h
        call    vbe_phase
        mov     bx, 0117h
        call    vbe_phase

        mov     ax, 0003h
        int     10h
        mov     si, msg_done
        call    sputs
        call    acpi_off
        mov     si, msg_nooff
        call    sputs
        mov     ax, 4C00h
        int     21h

; ---------------------------------------------------------------------------------------------
; the pictures

text_bars:                                      ; 80x25 cells of DBh, colour = column / 5
        push    es
        mov     ax, 0B800h
        mov     es, ax
        xor     di, di
        mov     dx, 25
.row:   xor     bx, bx                          ; colour
.bar:   mov     ah, bl
        mov     al, 0DBh
        mov     cx, 5
        rep     stosw
        inc     bl
        cmp     bl, 16
        jb      .bar
        dec     dx
        jnz     .row
        pop     es
        ret

bars13:                                         ; 320x200, 16 bars of 20 pixels
        push    es
        mov     ax, 0A000h
        mov     es, ax
        xor     di, di
        mov     dx, 200
.row:   xor     bx, bx
.bar:   mov     al, bl
        mov     cx, 20
        rep     stosb
        inc     bl
        cmp     bl, 16
        jb      .bar
        dec     dx
        jnz     .row
        pop     es
        ret

; ---------------------------------------------------------------------------------------------
; VBE

vbe_info:
        push    es
        push    ds
        pop     es
        mov     di, vbe_buf
        mov     dword [di], '2EBV'              ; "VBE2": ask for the VBE 2.0 fields
        mov     ax, 4F00h
        int     10h
        mov     [rc], ax
        mov     si, msg_vbe
        call    sputs
        mov     ax, [rc]
        call    puthex16
        cmp     word [rc], 004Fh
        jne     .end
        mov     si, msg_ver
        call    sputs
        mov     ax, [vbe_buf + 4]               ; version, BCD
        call    puthex16
        mov     si, msg_mem
        call    sputs
        mov     ax, [vbe_buf + 12h]             ; total memory, 64K blocks
        call    puthex16
        mov     si, msg_modes
        call    sputs
        lds     si, [vbe_buf + 0Eh]             ; the mode list (far pointer)
        mov     cx, 128                         ; at most
.m:     lodsw
        cmp     ax, 0FFFFh
        je      .mend
        push    ds
        push    cs
        pop     ds
        push    ax
        mov     al, ','
        call    sputc
        pop     ax
        call    puthex16
        pop     ds
        loop    .m
.mend:  push    cs
        pop     ds
.end:   mov     si, msg_crlf
        call    sputs
        pop     es
        ret

; BX = mode: 4F01h, then 4F02h, then the bars in bank 0 if it was set
vbe_phase:
        mov     [mode], bx
        push    es
        push    ds
        pop     es
        mov     di, mode_info
        mov     cx, 128
        xor     ax, ax
        rep     stosw
        mov     di, mode_info
        mov     cx, bx
        mov     ax, 4F01h
        int     10h
        mov     [rc_info], ax
        mov     bx, [mode]
        mov     ax, 4F02h
        int     10h
        mov     [rc], ax
        pop     es

        mov     si, msg_vbeph
        call    sputs
        mov     ax, [mode]
        call    puthex16
        mov     si, msg_set
        call    sputs
        mov     ax, [rc]
        call    puthex16
        mov     si, msg_info
        call    sputs
        mov     ax, [rc_info]
        call    puthex16
        mov     si, msg_attr
        call    sputs
        mov     ax, [mode_info]                 ; mode attributes
        call    puthex16
        mov     si, msg_win
        call    sputs
        mov     ax, [mode_info + 08h]           ; window A segment
        call    puthex16
        mov     si, msg_gran
        call    sputs
        mov     ax, [mode_info + 04h]           ; window granularity, K
        call    puthex16
        mov     si, msg_pitch
        call    sputs
        mov     ax, [mode_info + 10h]           ; bytes per scan line
        call    puthex16
        mov     si, msg_w
        call    sputs
        mov     ax, [mode_info + 12h]
        call    puthex16
        mov     si, msg_h
        call    sputs
        mov     ax, [mode_info + 14h]
        call    puthex16
        mov     si, msg_bpp
        call    sputs
        mov     al, [mode_info + 19h]
        call    puthex
        cmp     word [rc], 004Fh
        jne     .skip
        cmp     word [rc_info], 004Fh
        jne     .skip
        call    vbe_bars
        mov     si, msg_rows
        call    sputs
        mov     ax, [rows]
        call    puthex16
.skip:  call    ready
        ret

vbe_bars:                                       ; 16 bars in the rows bank 0 holds
        push    es
        mov     ax, [mode_info + 08h]
        test    ax, ax
        jnz     .seg
        mov     ax, 0A000h
.seg:   mov     es, ax
        mov     bx, [mode_info + 10h]           ; pitch
        test    bx, bx
        jz      .done
        xor     dx, dx
        mov     ax, 0FFFFh
        div     bx
        cmp     ax, [mode_info + 14h]
        jbe     .r
        mov     ax, [mode_info + 14h]
.r:     mov     [rows], ax
        mov     ax, [mode_info + 12h]
        shr     ax, 4
        mov     [barw], ax
        xor     bp, bp                          ; row
.row:   cmp     bp, [rows]
        jae     .done
        mov     ax, bp
        mul     word [mode_info + 10h]
        mov     di, ax
        xor     bx, bx                          ; bar
.bar:   mov     cx, [barw]
        cmp     byte [mode_info + 19h], 8
        jne     .w16
        mov     al, bl
        rep     stosb
        jmp     .next
.w16:   push    bx
        shl     bx, 1
        mov     ax, [cga565 + bx]
        pop     bx
        rep     stosw
.next:  inc     bx
        cmp     bx, 16
        jb      .bar
        inc     bp
        jmp     .row
.done:  pop     es
        ret

; ---------------------------------------------------------------------------------------------
; the harness

; " ready", CR LF, then wait for one byte on COM1 (or about 60 s)
ready:
        mov     si, msg_ready
        call    sputs
        mov     dx, [com1]
        test    dx, dx
        jz      .ret
        push    es
        mov     ax, 40h
        mov     es, ax
        sti
        mov     bx, [es:6Ch]
        add     dx, 5                           ; line status: bit 0 = data ready
.p:     in      al, dx
        test    al, 1
        jnz     .got
        mov     ax, [es:6Ch]
        sub     ax, bx
        cmp     ax, READY_TICKS
        jb      .p
        jmp     .out
.got:   sub     dx, 5
        in      al, dx
.out:   pop     es
.ret:   ret

sputs:                                          ; SI = 0-terminated string, to COM1
        push    ax
.c:     lodsb
        test    al, al
        jz      .e
        call    sputc
        jmp     .c
.e:     pop     ax
        ret

sputc:                                          ; AL to COM1 (polled, with a timeout)
        push    ax
        push    bx
        push    dx
        push    si
        push    es
        mov     bl, al
        mov     dx, [cs:com1]
        test    dx, dx
        jz      .out
        add     dx, 5                           ; bit 5 = transmit holding register empty
        ; The timeout is in BIOS ticks, not polls: when the chardev's socket is full, QEMU keeps
        ; the byte in the shift register and the next one in THR until the socket takes more, and
        ; a count of polls (64K once) ran out in CI and bytes were lost. Ticks stop with the
        ; machine, so only a port that never takes a byte waits the whole TX_TICKS.
        mov     ax, 40h
        mov     es, ax
        sti
        mov     si, [es:6Ch]
.w:     in      al, dx
        test    al, 20h
        jnz     .tx
        mov     ax, [es:6Ch]
        sub     ax, si
        cmp     ax, TX_TICKS
        jb      .w
        jmp     .out
.tx:    sub     dx, 5
        mov     al, bl
        out     dx, al
.out:   pop     es
        pop     si
        pop     dx
        pop     bx
        pop     ax
        ret

puthex16:                                       ; AX as four hex digits
        push    ax
        mov     al, ah
        call    puthex
        pop     ax
        jmp     puthex

puthex:                                         ; AL as two hex digits
        push    ax
        shr     al, 4
        call    .nib
        pop     ax
        push    ax
        and     al, 0Fh
        call    .nib
        pop     ax
        ret
.nib:   add     al, '0'
        cmp     al, '9'
        jbe     .p
        add     al, 7
.p:     jmp     sputc

; ---------------------------------------------------------------------------------------------
; ACPI soft-off (S5), as AUDTEST (e2e/audio/audtest.asm): PM1a_CNT = PMBASE + 4, SLP_EN | SLP_TYP 0,
; PMBASE from the PIIX4 PM function (00:01.3) or the ICH9 LPC bridge (00:1f.0), register 40h.

acpi_off:
        mov     eax, 80000B00h
        call    pci_read
        cmp     eax, 71138086h
        je      .piix
        mov     eax, 8000F800h
        call    pci_read
        cmp     eax, 29188086h
        jne     .none
        mov     eax, 8000F840h
        jmp     .base
.piix:  mov     eax, 80000B40h
.base:  call    pci_read
        and     ax, 0FFC0h
        jz      .none
        mov     dx, ax
        add     dx, 4
        mov     ax, 2000h
        out     dx, ax
        push    es
        mov     ax, 40h
        mov     es, ax
        sti
        mov     bx, [es:6Ch]
.w:     mov     ax, [es:6Ch]
        sub     ax, bx
        cmp     ax, 18
        jb      .w
        pop     es
.none:  ret

pci_read:
        mov     dx, 0CF8h
        out     dx, eax
        mov     dx, 0CFCh
        in      eax, dx
        ret

; ---------------------------------------------------------------------------------------------

cga565  dw      C565(000h, 000h, 000h), C565(000h, 000h, 0AAh), C565(000h, 0AAh, 000h), C565(000h, 0AAh, 0AAh)
        dw      C565(0AAh, 000h, 000h), C565(0AAh, 000h, 0AAh), C565(0AAh, 055h, 000h), C565(0AAh, 0AAh, 0AAh)
        dw      C565(055h, 055h, 055h), C565(055h, 055h, 0FFh), C565(055h, 0FFh, 055h), C565(055h, 0FFh, 0FFh)
        dw      C565(0FFh, 055h, 055h), C565(0FFh, 055h, 0FFh), C565(0FFh, 0FFh, 055h), C565(0FFh, 0FFh, 0FFh)

msg_hello       db      'DISPTEST: wsh-pve display matrix', 13, 10, 0
msg_text        db      'DISPTEST phase=text mode=0003 w=02D0 h=0190', 0
msg_m13         db      'DISPTEST phase=mode13 mode=0013 w=0140 h=00C8', 0
msg_vbe         db      'DISPTEST phase=vbe rc=', 0
msg_ver         db      ' ver=', 0
msg_mem         db      ' mem64k=', 0
msg_modes       db      ' modes=', 0
msg_vbeph       db      'DISPTEST phase=vbe', 0
msg_set         db      ' set=', 0
msg_info        db      ' info=', 0
msg_attr        db      ' attr=', 0
msg_win         db      ' win=', 0
msg_gran        db      ' gran=', 0
msg_pitch       db      ' pitch=', 0
msg_w           db      ' w=', 0
msg_h           db      ' h=', 0
msg_bpp         db      ' bpp=', 0
msg_rows        db      ' rows=', 0
msg_ready       db      ' ready', 13, 10, 0
msg_crlf        db      13, 10, 0
msg_done        db      'DISPTEST: done', 13, 10, 0
msg_nooff       db      'DISPTEST: ACPI power off did not happen', 13, 10, 0

com1            dw      0
rc              dw      0
rc_info         dw      0
mode            dw      0
rows            dw      0
barw            dw      0

vbe_buf         times 512 db 0
mode_info       times 256 db 0
