/*
 * Classic Right-Hand Sidebar, Tactical Minimap Radar, Compute Power Bar,
 * Two-Column LLM Infrastructure & AI Agent Production Strips, Selection Brackets, Health Bars,
 * Building Placement Footprint Grid, and Custom Hardware RTS Cursor for Commit Wars.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_UI_H
#define WSH_CNC_UI_H

static float frame_ms_hist[120];
static int frame_ms_idx;

static float ui_scale(void)
{
	return cnc_view.h * (1.0f / 480.0f);
}

static float text_scale(float u)
{
	return u >= 2.2f ? 2.0f : u >= 1.45f ? 1.5f : 1.0f;
}

static int sidebar_width(int h)
{
	return (int)(172.0f * (h * (1.0f / 480.0f)));
}

enum {
	CURSOR_NORMAL = 0,
	CURSOR_MOVE = 1,
	CURSOR_ATTACK = 2,
	CURSOR_HARVEST = 3,
	CURSOR_ENTER = 4,
	CURSOR_REPAIR = 5,
	CURSOR_SELL = 6,
	CURSOR_SUPER = 7,
};

struct ui_hit {
	int kind; /* 0=none, 1=minimap, 2=repair, 3=sell, 4=super, 5=bldg_btn, 6=unit_btn */
	int id;
	float rx, ry; /* normalized 0..1 inside minimap */
};

static struct {
	float sb_x0;
	float map_x0, map_y0, map_sz;
	float act_y0, act_h;
	float grid_y0, row_h, col_w;
	int bldg_list[12], n_bldg_btns;
	int unit_list[12], n_unit_btns;
	char tip_title[48], tip_desc[64];
} ui_lay;

static void compute_ui_layout(int team)
{
	float u = ui_scale();
	float W = (float)cnc_view.w;
	float sbw = (float)(cnc_view.w - cnc_view.vp_w);
	ui_lay.sb_x0 = W - sbw;
	ui_lay.map_x0 = ui_lay.sb_x0 + 18.0f * u;
	ui_lay.map_y0 = 28.0f * u;
	ui_lay.map_sz = sbw - 24.0f * u;
	if (ui_lay.map_sz > 136.0f * u)
		ui_lay.map_sz = 136.0f * u;

	ui_lay.act_y0 = ui_lay.map_y0 + ui_lay.map_sz + 5.0f * u;
	ui_lay.act_h = 18.0f * u;

	ui_lay.grid_y0 = ui_lay.act_y0 + ui_lay.act_h + 5.0f * u;
	ui_lay.row_h = 24.0f * u;
	ui_lay.col_w = (sbw - 22.0f * u) * 0.5f;

	ui_lay.n_bldg_btns = 0;
	for (int bt = 1; bt < BT_COUNT; bt++) {
		if (bt == BT_HUB)
			continue;
		if (can_build_bldg(team, bt))
			ui_lay.bldg_list[ui_lay.n_bldg_btns++] = bt;
	}
	ui_lay.n_unit_btns = 0;
	for (int ut = 0; ut < UT_COUNT; ut++) {
		if (can_build_unit(team, ut))
			ui_lay.unit_list[ui_lay.n_unit_btns++] = ut;
	}
}

static struct ui_hit ui_hit_test(int mx, int my)
{
	struct ui_hit h = {0, -1, 0, 0};
	float u = ui_scale();
	if (mx < (int)ui_lay.sb_x0)
		return h;
	if (mx >= ui_lay.map_x0 && mx < ui_lay.map_x0 + ui_lay.map_sz &&
	    my >= ui_lay.map_y0 && my < ui_lay.map_y0 + ui_lay.map_sz) {
		h.kind = 1;
		h.rx = (mx - ui_lay.map_x0) / ui_lay.map_sz;
		h.ry = (my - ui_lay.map_y0) / ui_lay.map_sz;
		return h;
	}
	/* Repair / Sell / Superweapon row */
	if (my >= ui_lay.act_y0 && my < ui_lay.act_y0 + ui_lay.act_h) {
		float x0 = ui_lay.sb_x0 + 16.0f * u;
		float bw = (cnc_view.w - x0 - 6.0f * u) / 3.0f;
		int idx = (int)((mx - x0) / bw);
		if (idx == 0) h.kind = 2;
		else if (idx == 1) h.kind = 3;
		else if (idx == 2) h.kind = 4;
		return h;
	}
	/* Two-column build strips */
	float gx0 = ui_lay.sb_x0 + 16.0f * u;
	if (my >= ui_lay.grid_y0 && mx >= gx0) {
		int row = (int)((my - ui_lay.grid_y0) / (ui_lay.row_h + 2.0f * u));
		int col = (mx >= gx0 + ui_lay.col_w + 2.0f * u) ? 1 : 0;
		if (row >= 0 && row < 9) {
			if (col == 0 && row < ui_lay.n_bldg_btns) {
				h.kind = 5;
				h.id = ui_lay.bldg_list[row];
			} else if (col == 1 && row < ui_lay.n_unit_btns) {
				h.kind = 6;
				h.id = ui_lay.unit_list[row];
			}
		}
	}
	return h;
}

/* Draw selection brackets, health bars, harvester fullness pips & rally lines over 3D battlefield */
static void draw_battlefield_overlays(int pteam, int check_mode)
{
	float u = ui_scale();
	float ts = text_scale(u);

	/* Building placement footprint preview on terrain */
	if (gs.cursor_mode == MODE_PLACE && gs.sides[pteam].b_ready && gs.hover_gx >= 0) {
		int bt = gs.sides[pteam].b_queue;
		int sz = binfo[bt].size;
		int ok_all = can_place_at(pteam, bt, gs.hover_gx, gs.hover_gz);
		for (int dz = 0; dz < sz; dz++) {
			for (int dx = 0; dx < sz; dx++) {
				int gx = gs.hover_gx + dx, gz = gs.hover_gz + dz;
				if (gx < 0 || gx >= gs.map_n || gz < 0 || gz >= gs.map_n)
					continue;
				int tile_ok = ok_all && tile_buildable(pteam, gx, gz);
				float x0 = gx * CELL, z0 = gz * CELL, y = tile_h(gx, gz) + 0.18f;
				float sx[4], sy[4];
				if (world_to_screen(x0, y, z0, &sx[0], &sy[0]) &&
				    world_to_screen(x0 + CELL, y, z0, &sx[1], &sy[1]) &&
				    world_to_screen(x0 + CELL, y, z0 + CELL, &sx[2], &sy[2]) &&
				    world_to_screen(x0, y, z0 + CELL, &sx[3], &sy[3])) {
					uint32_t col = tile_ok ? 0xd040ff70U : 0xd0ff3830U;
					for (int k = 0; k < 4; k++)
						hud_line(sx[k], sy[k], sx[(k + 1) & 3], sy[(k + 1) & 3], 2.0f * u, col);
				}
			}
		}
	}

	/* Superweapon targeting reticle on terrain */
	if (gs.cursor_mode == MODE_SUPER && gs.hover_gx >= 0) {
		float wx = (gs.hover_gx + 0.5f) * CELL, wz = (gs.hover_gz + 0.5f) * CELL;
		float sx, sy;
		if (world_to_screen(wx, terrain_y(wx, wz) + 0.5f, wz, &sx, &sy) && sx < cnc_view.vp_w) {
			float r = 28.0f * u;
			hud_box_outline(sx - r, sy - r, sx + r, sy + r, 2.0f * u, 0xffff3828U);
			hud_line(sx - r * 1.3f, sy, sx + r * 1.3f, sy, 1.8f * u, 0xffffc838U);
			hud_line(sx, sy - r * 1.3f, sx, sy + r * 1.3f, 1.8f * u, 0xffffc838U);
		}
	}

	/* Selected / Damaged Buildings: corner brackets + health bar + primary badge */
	int spec = gs.player_ai;
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active)
			continue;
		int vis = spec || are_allies(pteam, b->team) || (fow_view_at(pteam, b->gx, b->gz) == FOW_VISIBLE);
		if (!vis)
			continue;
		if (!b->selected && b->hp >= b->max_hp)
			continue;
		float sx, sy;
		if (!world_to_screen(b->x, b->y + 4.5f, b->z, &sx, &sy) || sx >= cnc_view.vp_w - 4)
			continue;
		float hw = (binfo[b->type].size * 15.0f) * u;
		float hh = hw * 0.72f;
		if (b->selected) {
			uint32_t bc = (b->team == pteam) ? 0xffe8ffefU : are_allies(pteam, b->team) ? 0xff78f0ffU : 0xffff6858U;
			float c = 6.0f * u;
			hud_line(sx - hw, sy - hh, sx - hw + c, sy - hh, 1.8f * u, bc);
			hud_line(sx - hw, sy - hh, sx - hw, sy - hh + c, 1.8f * u, bc);
			hud_line(sx + hw, sy - hh, sx + hw - c, sy - hh, 1.8f * u, bc);
			hud_line(sx + hw, sy - hh, sx + hw, sy - hh + c, 1.8f * u, bc);
			hud_line(sx - hw, sy + hh, sx - hw + c, sy + hh, 1.8f * u, bc);
			hud_line(sx - hw, sy + hh, sx - hw, sy + hh - c, 1.8f * u, bc);
			hud_line(sx + hw, sy + hh, sx + hw - c, sy + hh, 1.8f * u, bc);
			hud_line(sx + hw, sy + hh, sx + hw, sy + hh - c, 1.8f * u, bc);
			if (b->team == pteam && (b->type == BT_CLI || b->type == BT_FOUNDRY)) {
				float rx, ry;
				if (world_to_screen(b->rally_x, terrain_y(b->rally_x, b->rally_z) + 0.5f, b->rally_z, &rx, &ry) && rx < cnc_view.vp_w) {
					hud_line(sx, sy, rx, ry, 1.4f * u, 0xa058ff88U);
					hud_box_outline(rx - 4.0f * u, ry - 4.0f * u, rx + 4.0f * u, ry + 4.0f * u, 1.5f * u, 0xff58ff88U);
				}
			}
		}
		float frac = (float)b->hp / (float)b->max_hp;
		if (frac < 0.0f) frac = 0.0f;
		uint32_t hc = frac > 0.5f ? 0xff38ec58U : frac > 0.25f ? 0xfff8c828U : 0xfff83028U;
		hud_quad(sx - hw, sy - hh - 6.0f * u, sx + hw, sy - hh - 2.0f * u, 0xd00c1018U);
		hud_quad(sx - hw + 1.0f, sy - hh - 5.0f * u, sx - hw + (hw * 2.0f - 2.0f) * frac, sy - hh - 3.0f * u, hc);
		if (b->repairing)
			hud_text(sx - 18.0f * u, sy - hh - 16.0f * u, ts, 0xffffdf58U, "REPAIR");
	}

	/* Selected / Damaged Units: brackets + health bar + Harvester crystal pips + group number */
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *un = &gs.units[i];
		if (!un->active)
			continue;
		int gx = (int)(un->x / CELL), gz = (int)(un->z / CELL);
		if (gx < 0 || gx >= gs.map_n || gz < 0 || gz >= gs.map_n)
			continue;
		if (!spec && !are_allies(pteam, un->team) && (fow_view_at(pteam, gx, gz) != FOW_VISIBLE || un->cloaked))
			continue;
		if (!un->selected && un->hp >= un->max_hp)
			continue;
		float sx, sy;
		if (!world_to_screen(un->x, un->y + 2.6f, un->z, &sx, &sy) || sx >= cnc_view.vp_w - 4)
			continue;
		float r = (uinfo[un->type].rad * 5.2f + 5.0f) * u;
		if (un->selected) {
			uint32_t bc = (un->team == pteam) ? 0xffffffffU : are_allies(pteam, un->team) ? 0xff78f0ffU : 0xffff5848U;
			float c = 4.5f * u;
			hud_line(sx - r, sy - r, sx - r + c, sy - r, 1.6f * u, bc);
			hud_line(sx - r, sy - r, sx - r, sy - r + c, 1.6f * u, bc);
			hud_line(sx + r, sy - r, sx + r - c, sy - r, 1.6f * u, bc);
			hud_line(sx + r, sy - r, sx + r, sy - r + c, 1.6f * u, bc);
			hud_line(sx - r, sy + r, sx - r + c, sy + r, 1.6f * u, bc);
			hud_line(sx - r, sy + r, sx - r, sy + r - c, 1.6f * u, bc);
			hud_line(sx + r, sy + r, sx + r - c, sy + r, 1.6f * u, bc);
			hud_line(sx + r, sy + r, sx + r, sy + r - c, 1.6f * u, bc);
			if (un->group > 0) {
				char gb[4] = {(char)('0' + un->group), 0};
				hud_text(sx - r, sy + r - 9.0f * u, ts, 0xffffe478U, gb);
			}
		}
		float frac = (float)un->hp / (float)un->max_hp;
		if (frac < 0.0f) frac = 0.0f;
		uint32_t hc = frac > 0.5f ? 0xff38ec58U : frac > 0.25f ? 0xfff8c828U : 0xfff83028U;
		hud_quad(sx - r, sy - r - 5.5f * u, sx + r, sy - r - 2.0f * u, 0xd00c1018U);
		hud_quad(sx - r + 1.0f, sy - r - 4.5f * u, sx - r + (r * 2.0f - 2.0f) * frac, sy - r - 2.8f * u, hc);

		/* Classic 5-pip Harvester Token load bar! */
		if (un->type == UT_HARVESTER && un->selected) {
			int pips = (un->cargo * 5 + HARV_CAP - 1) / HARV_CAP;
			if (un->cargo == 0)
				pips = 0;
			float pw = (r * 2.0f) / 5.0f;
			for (int p = 0; p < 5; p++) {
				uint32_t pc = p < pips ? (un->gem_cargo > 0 ? 0xffffcc28U : 0xff38f8c8U) : 0xb0182028U;
				hud_quad(sx - r + p * pw + 0.8f, sy + r + 2.0f * u,
					 sx - r + (p + 1) * pw - 0.8f, sy + r + 5.2f * u, pc);
			}
		}
	}

	/* Band-box drag selection rectangle */
	if (gs.drag_active && !check_mode) {
		float x0 = (float)(gs.drag_x0 < gs.mx ? gs.drag_x0 : gs.mx);
		float x1 = (float)(gs.drag_x0 > gs.mx ? gs.drag_x0 : gs.mx);
		float y0 = (float)(gs.drag_y0 < gs.my ? gs.drag_y0 : gs.my);
		float y1 = (float)(gs.drag_y0 > gs.my ? gs.drag_y0 : gs.my);
		if (x1 > cnc_view.vp_w - 2)
			x1 = (float)(cnc_view.vp_w - 2);
		hud_quad(x0, y0, x1, y1, 0x2458ff88U);
		hud_box_outline(x0, y0, x1, y1, 1.5f * u, 0xff80ffa8U);
	}
}

/* Draw the Classic Right Sidebar, Minimap, Compute Meter, Production Strips & Banners */
static void draw_sidebar_and_hud(const char *api_name, float fps, int show_fps, int check_mode)
{
	int spec = gs.player_ai && !check_mode;
	int pteam = spec ? (gs.spec_team % gs.num_teams) : 0;
	const struct side *ps = &gs.sides[pteam];
	compute_ui_layout(pteam);

	float W = (float)cnc_view.w, H = (float)cnc_view.h;
	float u = ui_scale();
	float ts = text_scale(u);
	float sbx = ui_lay.sb_x0;
	char buf[112];

	/* 1. Right Sidebar Metal Chassis Background & Bezel */
	uint32_t accent = 0xff000000U | side_color_rgb(pteam);
	hud_quad(sbx, 0, W, H, 0xff161a24U);
	hud_quad(sbx, 0, sbx + 2.5f * u, H, 0xff6e788cU);
	hud_quad(sbx + 2.5f * u, 0, sbx + 4.5f * u, H, accent);

	/* 2. Top AI Tokens Counter Bar (probed by -check!) */
	hud_quad(sbx + 6.0f * u, 4.0f * u, W - 4.0f * u, 24.0f * u, 0xff0c121cU);
	hud_box_outline(sbx + 6.0f * u, 4.0f * u, W - 4.0f * u, 24.0f * u, 1.2f * u, accent);
	cnc_fmt(buf, sizeof(buf), "TOKENS: %d", ps->disp_tokens);
	hud_text(sbx + 11.0f * u, 9.0f * u, ts, 0xff58ffd0U, buf);

	/* 3. Vertical Compute / Power Bar along left edge of Sidebar */
	float pbx0 = sbx + 7.0f * u, pbx1 = sbx + 15.0f * u;
	float pby0 = ui_lay.map_y0, pby1 = H - 46.0f * u;
	hud_quad(pbx0, pby0, pbx1, pby1, 0xff0a0e16U);
	hud_box_outline(pbx0, pby0, pbx1, pby1, 1.0f * u, 0xff485264U);
	{
		int prod = ps->power_out, use = ps->power_use;
		float cap = (float)(prod > use ? prod : use);
		if (cap < 100.0f)
			cap = 100.0f;
		cap *= 1.15f;
		float ph = (pby1 - pby0 - 2.0f) * (prod / cap);
		float uh = (pby1 - pby0 - 2.0f) * (use / cap);
		uint32_t pcol = (prod < use) ? 0xfff83028U : (prod < use + 25) ? 0xfff8c828U : 0xff28e868U;
		hud_quad(pbx0 + 1.0f, pby1 - 1.0f - ph, pbx1 - 1.0f, pby1 - 1.0f, pcol);
		/* Demand marker line */
		float uy = pby1 - 1.0f - uh;
		hud_quad(pbx0 - 1.0f * u, uy - 1.2f * u, pbx1 + 1.5f * u, uy + 1.2f * u, 0xffffffffU);
	}

	/* 4. Tactical Minimap Radar (always online in Spectator Mode; online with powered Radar in 1P!) */
	float mx0 = ui_lay.map_x0, my0 = ui_lay.map_y0, msz = ui_lay.map_sz;
	hud_quad(mx0, my0, mx0 + msz, my0 + msz, 0xff0a1018U);
	int radar_on = spec || (ps->has_radar && !ps->low_power);
	if (radar_on || check_mode) {
		int N = gs.map_n;
		int mstep = N >= 256 ? 4 : N >= 192 ? 3 : 2;
		float cs = msz * (1.0f / (float)N);
		/* Draw coarse 64x64 terrain/token blocks across 128/192/256 map, then crisp entity blips */
		for (int gz = 0; gz < N; gz += mstep) {
			for (int gx = 0; gx < N; gx += mstep) {
				uint8_t fw = spec ? FOW_VISIBLE : fow_view_at(pteam, gx, gz);
				if (fw == FOW_UNSEEN && !check_mode)
					continue;
				uint32_t col = 0xff2c382cU;
				if (gs.ttype[gz][gx] == TT_WATER)
					col = 0xff1c4c7cU;
				else if (gs.ttype[gz][gx] == TT_CLIFF)
					col = 0xff54504cU;
				else if (gs.ttype[gz][gx] == TT_BRIDGE)
					col = 0xff78746cU;
				if (gs.shards[gz][gx] > 0)
					col = gs.gems[gz][gx] ? 0xffe8b824U : 0xff28d8a0U;
				if (fw == FOW_SHROUD)
					col = 0xff000000U | (((col >> 1) & 0x7f7f7fU));
				hud_quad(mx0 + gx * cs, my0 + gz * cs, mx0 + (gx + mstep) * cs, my0 + (gz + mstep) * cs, col);
			}
		}
		for (int i = 0; i < MAX_BLDGS; i++) {
			const struct bldg *b = &gs.bldgs[i];
			if (!b->active)
				continue;
			if (!spec && !are_allies(pteam, b->team) && fow_view_at(pteam, b->gx, b->gz) == FOW_UNSEEN)
				continue;
			uint32_t bc = 0xff000000U | side_color_rgb(b->team);
			float sz = binfo[b->type].size * cs;
			if (sz < 2.5f) sz = 2.5f;
			hud_quad(mx0 + b->gx * cs, my0 + b->gz * cs, mx0 + b->gx * cs + sz, my0 + b->gz * cs + sz, bc);
		}
		for (int i = 0; i < MAX_UNITS; i++) {
			const struct unit *un = &gs.units[i];
			if (!un->active)
				continue;
			int gx = (int)(un->x / CELL), gz = (int)(un->z / CELL);
			if (gx < 0 || gx >= N || gz < 0 || gz >= N)
				continue;
			if (!spec && !are_allies(pteam, un->team) && (fow_view_at(pteam, gx, gz) != FOW_VISIBLE || un->cloaked))
				continue;
			uint32_t uc = 0xff000000U | side_color_rgb(un->team);
			float px = mx0 + (un->x / CELL) * cs, pz = my0 + (un->z / CELL) * cs;
			hud_quad(px - 1.2f * u, pz - 1.2f * u, px + 1.2f * u, pz + 1.2f * u, uc);
		}
		/* White camera focus rectangle on minimap (scales dynamically with zoom!) */
		{
			float cx = mx0 + (cam.tx / CELL) * cs, cz = my0 + (cam.tz / CELL) * cs;
			float rw = (cam.dist * 0.13f) * cs, rh = (cam.dist * 0.10f) * cs;
			hud_box_outline(cx - rw, cz - rh, cx + rw, cz + rh, 1.0f * u, 0xd0ffffffU);
		}
	} else {
		/* Offline emblem + faction badge */
		hud_text(mx0 + 8.0f * u, my0 + msz * 0.34f, ts, accent,
			 ps->faction == FACTION_FRONTIER ? "FRONTIER OS" : "SYNDICATE OS");
		hud_text(mx0 + 8.0f * u, my0 + msz * 0.52f, ts,
			 ps->low_power ? 0xffff4838U : 0xff8894a8U,
			 ps->low_power ? "LOW COMPUTE!" : "NO RADAR ARRAY");
	}
	hud_box_outline(mx0, my0, mx0 + msz, my0 + msz, 1.4f * u, accent);

	/* 5. Action Row: [REPAIR] [SELL] [SUPERWEAPON] */
	{
		float ax0 = sbx + 16.0f * u, ay0 = ui_lay.act_y0, ah = ui_lay.act_h;
		float bw = (W - ax0 - 6.0f * u) / 3.0f;
		const char *slabel = ps->faction == FACTION_FRONTIER ? "FORCE" : "KILL-9";
		for (int k = 0; k < 3; k++) {
			float bx0 = ax0 + k * bw, bx1 = bx0 + bw - 2.0f * u;
			int active_m = (k == 0 && gs.cursor_mode == MODE_REPAIR) ||
				       (k == 1 && gs.cursor_mode == MODE_SELL) ||
				       (k == 2 && gs.cursor_mode == MODE_SUPER);
			int enabled = (k < 2) || (ps->has_lab && ps->super_ready);
			uint32_t bg = active_m ? 0xff685218U : enabled ? 0xff222a3aU : 0xff141820U;
			uint32_t brd = active_m ? 0xffffdc48U : (k == 2 && ps->super_ready) ? 0xffff4838U : 0xff4e5a70U;
			hud_quad(bx0, ay0, bx1, ay0 + ah, bg);
			if (k == 2 && ps->has_lab && !ps->super_ready) {
				float sf = ps->super_prog / SUPER_CHARGE_TIME;
				hud_quad(bx0 + 1.0f, ay0 + 1.0f, bx0 + (bx1 - bx0 - 2.0f) * sf, ay0 + ah - 1.0f, 0x80a83028U);
			}
			hud_box_outline(bx0, ay0, bx1, ay0 + ah, 1.0f * u, brd);
			const char *lbl = k == 0 ? "REPAIR" : k == 1 ? "SELL" : slabel;
			uint32_t tc = !enabled ? 0xff586274U : active_m ? 0xfffff098U : 0xffe0e8f8U;
			hud_text(bx0 + 3.0f * u, ay0 + 4.0f * u, ts * 0.88f, tc, lbl);
		}
	}

	/* 6. Two-Column Build Grid: Structures (left) & AI Agents (right) */
	ui_lay.tip_title[0] = 0;
	ui_lay.tip_desc[0] = 0;
	struct ui_hit hov = ui_hit_test(gs.mx, gs.my);
	if (hov.kind == 2) {
		str_copy(ui_lay.tip_title, "REPAIR STRUCTURE", sizeof(ui_lay.tip_title));
		str_copy(ui_lay.tip_desc, "RESTORES HP FOR TOKENS", sizeof(ui_lay.tip_desc));
	} else if (hov.kind == 3) {
		str_copy(ui_lay.tip_title, "SELL STRUCTURE", sizeof(ui_lay.tip_title));
		str_copy(ui_lay.tip_desc, "REFUNDS 50% AI TOKENS", sizeof(ui_lay.tip_desc));
	} else if (hov.kind == 4) {
		str_copy(ui_lay.tip_title, ps->faction == FACTION_FRONTIER ? "GIT PUSH --FORCE" : "KILL -9 OOM STRIKE", sizeof(ui_lay.tip_title));
		if (!ps->has_lab)
			str_copy(ui_lay.tip_desc, "REQUIRES WEIGHT LAB", sizeof(ui_lay.tip_desc));
		else if (ps->super_ready)
			str_copy(ui_lay.tip_desc, "READY! CLICK TARGET", sizeof(ui_lay.tip_desc));
		else
			cnc_fmt(ui_lay.tip_desc, sizeof(ui_lay.tip_desc), "CHARGING %d%%",
				(int)(ps->super_prog * 100.0f / SUPER_CHARGE_TIME));
	}

	float gx0 = sbx + 16.0f * u;
	for (int r = 0; r < ui_lay.n_bldg_btns && r < 9; r++) {
		int bt = ui_lay.bldg_list[r];
		float bx0 = gx0, bx1 = bx0 + ui_lay.col_w;
		float by0 = ui_lay.grid_y0 + r * (ui_lay.row_h + 2.0f * u), by1 = by0 + ui_lay.row_h;
		int building_this = (ps->b_queue == bt);
		int is_hov = (hov.kind == 5 && hov.id == bt);
		hud_quad(bx0, by0, bx1, by1, is_hov ? 0xff2c384eU : 0xff1e2432U);
		if (building_this) {
			float f = ps->b_ready ? 1.0f : (ps->b_prog / (float)binfo[bt].cost);
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx0 + (bx1 - bx0 - 2.0f) * f, by1 - 1.0f,
				 ps->b_ready ? 0x9040b858U : 0x802884c8U);
		}
		hud_box_outline(bx0, by0, bx1, by1, 1.0f * u,
				(building_this && ps->b_ready) ? 0xff68ff88U : is_hov ? 0xffffdc68U : 0xff445066U);
		hud_text(bx0 + 3.0f * u, by0 + 2.5f * u, ts * 0.85f, 0xfff0f4ffU, binfo[bt].short_name);
		if (building_this && ps->b_ready)
			hud_text(bx0 + 3.0f * u, by0 + 12.5f * u, ts * 0.82f, 0xff78ff90U, "READY!");
		else if (building_this && ps->b_paused)
			hud_text(bx0 + 3.0f * u, by0 + 12.5f * u, ts * 0.82f, 0xffffb848U, "HOLD");
		else {
			cnc_fmt(buf, sizeof(buf), "%dT", binfo[bt].cost);
			hud_text(bx0 + 3.0f * u, by0 + 12.5f * u, ts * 0.82f, 0xff58e8c0U, buf);
		}
		if (is_hov) {
			str_copy(ui_lay.tip_title, binfo[bt].name, sizeof(ui_lay.tip_title));
			cnc_fmt(ui_lay.tip_desc, sizeof(ui_lay.tip_desc), "%dT  PWR:%s%d",
				binfo[bt].cost, binfo[bt].power >= 0 ? "+" : "", binfo[bt].power);
		}
	}

	for (int r = 0; r < ui_lay.n_unit_btns && r < 9; r++) {
		int ut = ui_lay.unit_list[r];
		float bx0 = gx0 + ui_lay.col_w + 2.0f * u, bx1 = bx0 + ui_lay.col_w;
		float by0 = ui_lay.grid_y0 + r * (ui_lay.row_h + 2.0f * u), by1 = by0 + ui_lay.row_h;
		int qcnt = ps->u_qcount[ut];
		int active_u = (ps->u_active == ut && qcnt > 0);
		int is_hov = (hov.kind == 6 && hov.id == ut);
		hud_quad(bx0, by0, bx1, by1, is_hov ? 0xff2c384eU : 0xff1e2432U);
		if (active_u) {
			float f = ps->u_prog / (float)uinfo[ut].cost;
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx0 + (bx1 - bx0 - 2.0f) * f, by1 - 1.0f, 0x80c88828U);
		}
		hud_box_outline(bx0, by0, bx1, by1, 1.0f * u, active_u ? 0xffffc848U : is_hov ? 0xffffdc68U : 0xff445066U);
		hud_text(bx0 + 3.0f * u, by0 + 2.5f * u, ts * 0.85f, 0xfff0f4ffU, uinfo[ut].short_name);
		if (qcnt > 0)
			cnc_fmt(buf, sizeof(buf), "%dT X%d", uinfo[ut].cost, qcnt);
		else
			cnc_fmt(buf, sizeof(buf), "%dT", uinfo[ut].cost);
		hud_text(bx0 + 3.0f * u, by0 + 12.5f * u, ts * 0.82f, qcnt > 0 ? 0xffffdf68U : 0xff58e8c0U, buf);
		if (is_hov) {
			str_copy(ui_lay.tip_title, uinfo[ut].name, sizeof(ui_lay.tip_title));
			cnc_fmt(ui_lay.tip_desc, sizeof(ui_lay.tip_desc), "%dT  %s", uinfo[ut].cost, uinfo[ut].role);
		}
	}

	/* 7. Bottom Sidebar Info / Hover Tooltip Footer */
	float fy0 = H - 42.0f * u;
	hud_quad(sbx + 6.0f * u, fy0, W - 4.0f * u, H - 4.0f * u, 0xff0c1018U);
	hud_box_outline(sbx + 6.0f * u, fy0, W - 4.0f * u, H - 4.0f * u, 1.0f * u, 0xff3e485cU);
	if (ui_lay.tip_title[0]) {
		hud_text(sbx + 10.0f * u, fy0 + 5.0f * u, ts * 0.85f, 0xffffe488U, ui_lay.tip_title);
		hud_text(sbx + 10.0f * u, fy0 + 18.0f * u, ts * 0.82f, 0xffb8c8e0U, ui_lay.tip_desc);
	} else {
		cnc_fmt(buf, sizeof(buf), "PWR: %d/%dW", ps->power_use, ps->power_out);
		hud_text(sbx + 10.0f * u, fy0 + 5.0f * u, ts * 0.85f,
			 ps->low_power ? 0xffff4838U : 0xff78f098U, buf);
		cnc_fmt(buf, sizeof(buf), "%s %dx%d", api_name, cnc_view.w, cnc_view.h);
		hud_text(sbx + 10.0f * u, fy0 + 18.0f * u, ts * 0.80f, 0xff8896acU, buf);
	}

	/* 8. Top-Left Battlefield Status Strip (or Multi-Player Spectator Scoreboard) & Announcer Toast */
	if (!check_mode) {
		const char *mtag = (gs.num_teams == 4 && gs.team_mode == TEAM_MODE_2V2) ? "2V2" :
				   gs.num_teams == 4 ? "4P FFA" : gs.num_teams == 3 ? "3P FFA" : "1V1";
		float top_h = 24.0f * u;
		if (spec) {
			int ucnt[MAX_TEAMS] = {0, 0, 0, 0};
			for (int i = 0; i < MAX_UNITS; i++)
				if (gs.units[i].active && gs.units[i].team < MAX_TEAMS)
					ucnt[gs.units[i].team]++;
			float bw = 446.0f * u;
			if (bw > cnc_view.vp_w - 16.0f * u) bw = cnc_view.vp_w - 16.0f * u;
			top_h = (22.0f + gs.num_teams * 12.5f) * u;
			hud_quad(8.0f * u, 6.0f * u, 8.0f * u + bw, 6.0f * u + top_h, 0xd00c121cU);
			hud_box_outline(8.0f * u, 6.0f * u, 8.0f * u + bw, 6.0f * u + top_h, 1.2f * u, 0xff58ffd0U);
			cnc_fmt(buf, sizeof(buf), "SPECTATOR %s (%dx%d) | TAB:P%d  C:AUTOCAM %s  F4:SIZE F5:MODE P:PLAY",
				mtag, gs.map_n, gs.map_n, pteam + 1, gs.auto_cam ? "ON" : "OFF");
			hud_text(13.0f * u, 9.5f * u, ts * 0.78f, 0xff78ffe0U, buf);
			for (int t = 0; t < gs.num_teams; t++) {
				float ry = (22.0f + t * 12.0f) * u;
				uint32_t tc = 0xff000000U | side_color_rgb(t);
				hud_quad(13.0f * u, ry, 20.0f * u, ry + 8.5f * u, tc);
				const char *fn = gs.sides[t].faction == FACTION_FRONTIER ? "FRONTIER" : "SYNDICATE";
				if (gs.sides[t].eliminated)
					cnc_fmt(buf, sizeof(buf), "%sP%d (%s) %s - ELIMINATED",
						t == pteam ? ">" : " ", t + 1, side_corner_tag(t), fn);
				else
					cnc_fmt(buf, sizeof(buf), "%sP%d (%s) %-9s  %4dT  %2d UNITS%s",
						t == pteam ? ">" : " ", t + 1, side_corner_tag(t), fn,
						gs.sides[t].disp_tokens, ucnt[t],
						(gs.team_mode == TEAM_MODE_2V2 && gs.num_teams == 4) ?
						((t & 1) ? " [EAST]" : " [WEST]") : "");
				hud_text(24.0f * u, ry + 0.5f * u, ts * 0.80f,
					 gs.sides[t].eliminated ? 0xff6e7688U : (t == pteam ? 0xffffffffU : 0xffd8e4f8U), buf);
			}
		} else {
			float bw = 436.0f * u;
			if (bw > cnc_view.vp_w - 16.0f * u) bw = cnc_view.vp_w - 16.0f * u;
			hud_quad(8.0f * u, 6.0f * u, 8.0f * u + bw, 24.0f * u, 0xb80c121cU);
			hud_box_outline(8.0f * u, 6.0f * u, 8.0f * u + bw, 24.0f * u, 1.0f * u, accent);
			cnc_fmt(buf, sizeof(buf), "%s | %s %dx%d [F3:MAP F4:SIZE F5:4P P:SPEC]",
				ps->faction == FACTION_FRONTIER ? "FRONTIER" : "SYNDICATE",
				mtag, gs.map_n, gs.map_n);
			hud_text(13.0f * u, 10.0f * u, ts * 0.82f, 0xffe8f0ffU, buf);
		}

		if (gs.toast_t > 0.0f && gs.toast[0]) {
			float tw = text_w(gs.toast, ts) + 20.0f * u;
			float tx = (cnc_view.vp_w - tw) * 0.5f, ty = 12.0f * u + top_h;
			hud_quad(tx, ty, tx + tw, ty + 22.0f * u, 0xd0101624U);
			hud_box_outline(tx, ty, tx + tw, ty + 22.0f * u, 1.4f * u, 0xffffd448U);
			hud_text(tx + 10.0f * u, ty + 6.0f * u, ts, 0xffffec98U, gs.toast);
		}

		if (gs.victory != 0) {
			char vbuf[80];
			const char *vmsg;
			if (spec) {
				if (gs.team_mode == TEAM_MODE_2V2 && gs.num_teams == 4)
					cnc_fmt(vbuf, sizeof(vbuf), "%s COALITION VICTORIOUS!",
						(gs.winner_team & 1) ? "EAST (NE+SE)" : "WEST (SW+NW)");
				else
					cnc_fmt(vbuf, sizeof(vbuf), "PLAYER %d (%s) VICTORIOUS!",
						gs.winner_team + 1, side_corner_tag(gs.winner_team));
				vmsg = vbuf;
			} else {
				vmsg = gs.victory > 0 ? "MISSION ACCOMPLISHED - REPOSITORY MERGED!" :
							"MERGE CONFLICT FATAL - INFRASTRUCTURE LOST!";
			}
			float tw = text_w(vmsg, ts * 1.25f) + 32.0f * u;
			float tx = (cnc_view.vp_w - tw) * 0.5f, ty = H * 0.44f;
			uint32_t vc = (spec || gs.victory > 0) ? 0xff48ff88U : 0xffff4038U;
			hud_quad(tx, ty, tx + tw, ty + 42.0f * u, 0xe80c1220U);
			hud_box_outline(tx, ty, tx + tw, ty + 42.0f * u, 2.0f * u, vc);
			hud_text(tx + 16.0f * u, ty + 9.0f * u, ts * 1.25f, (spec || gs.victory > 0) ? 0xff78ffa8U : 0xffff6858U, vmsg);
			hud_text(tx + 16.0f * u, ty + 26.0f * u, ts * 0.85f, 0xffd0dcf0U, "F1/F2:NEW MATCH   F3:MAP   F4:SIZE (128/192/256)   F5:PLAYERS/2V2");
		}

		if (show_fps) {
			float fx = 8.0f * u, fy = 10.0f * u + top_h;
			hud_quad(fx, fy, fx + 120.0f * u, fy + 20.0f * u, 0xb80c121cU);
			cnc_fmt(buf, sizeof(buf), "%.1f FPS", fps);
			hud_text(fx + 6.0f * u, fy + 5.0f * u, ts, 0xff80ff98U, buf);
		}
	}
}

/* Draw crisp hardware tactical RTS cursor (works identically in fullscreen Glide and desktop -hostgl!) */
static void draw_rts_cursor(int mx, int my, int ctype, int check_mode)
{
	if (check_mode)
		return;
	float u = ui_scale();
	float x = (float)mx, y = (float)my;
	if (ctype == CURSOR_ATTACK || ctype == CURSOR_SUPER) {
		float r = 8.0f * u;
		uint32_t col = ctype == CURSOR_SUPER ? 0xffffc838U : 0xffff3828U;
		hud_box_outline(x - r, y - r, x + r, y + r, 1.8f * u, col);
		hud_line(x - r * 1.4f, y, x + r * 1.4f, y, 1.6f * u, col);
		hud_line(x, y - r * 1.4f, x, y + r * 1.4f, 1.6f * u, col);
	} else if (ctype == CURSOR_MOVE) {
		float r = 6.5f * u;
		hud_line(x - r, y, x + r, y, 2.0f * u, 0xff58ff88U);
		hud_line(x, y - r, x, y + r, 2.0f * u, 0xff58ff88U);
		hud_box_outline(x - 3.5f * u, y - 3.5f * u, x + 3.5f * u, y + 3.5f * u, 1.4f * u, 0xffffffffU);
	} else if (ctype == CURSOR_HARVEST) {
		float r = 7.5f * u;
		hud_box_outline(x - r, y - r, x + r, y + r, 1.8f * u, 0xff38ffd0U);
		hud_quad(x - 2.5f * u, y - 2.5f * u, x + 2.5f * u, y + 2.5f * u, 0xffffd840U);
	} else if (ctype == CURSOR_REPAIR || ctype == CURSOR_SELL || ctype == CURSOR_ENTER) {
		uint32_t col = ctype == CURSOR_SELL ? 0xffff5848U : 0xffffdf48U;
		hud_box_outline(x - 7.0f * u, y - 7.0f * u, x + 7.0f * u, y + 7.0f * u, 1.8f * u, col);
		hud_text(x + 9.0f * u, y - 4.0f * u, text_scale(u) * 0.85f, col,
			 ctype == CURSOR_SELL ? "SELL" : ctype == CURSOR_REPAIR ? "FIX" : "MERGE");
	} else {
		/* Classic crisp tactical pointer arrow with dark outline */
		hud_line(x + 1.0f, y + 1.0f, x + 11.0f * u, y + 11.0f * u, 3.2f * u, 0xd0000000U);
		hud_line(x, y, x + 10.0f * u, y + 10.0f * u, 2.0f * u, 0xff78ff98U);
		hud_line(x, y, x + 9.5f * u, y + 2.5f * u, 2.0f * u, 0xffffffffU);
		hud_line(x, y, x + 2.5f * u, y + 9.5f * u, 2.0f * u, 0xffffffffU);
	}
}

#endif
