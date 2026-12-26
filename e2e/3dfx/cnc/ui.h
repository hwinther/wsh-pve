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
	int bldg_list[16], bldg_locked[16], n_bldg_btns;
	int unit_list[16], unit_locked[16], n_unit_btns;
	char tip_title[48], tip_stats[72], tip_desc[72];
} ui_lay;

/* Plain-language build-menu help text (what the structure unlocks / does). */
static const char *bldg_help(int bt)
{
	switch (bt) {
	case BT_RACK: return "PROVIDES COMPUTE POWER FOR THE BASE";
	case BT_REFINERY: return "MINES TOKEN SHARDS (+ FREE SCRAPER RIG)";
	case BT_SILO: return "EXTRA TOKEN STORAGE - AVOIDS WASTE";
	case BT_CLI: return "TRAINS BOTS, SAPPERS & MERGE ENGINEERS";
	case BT_FOUNDRY: return "BUILDS VEHICLES, SCRAPERS & HEAVY AGENTS";
	case BT_RADAR: return "MAP SIGHT; UNLOCKS SAM, ORBITER & DEFENSES";
	case BT_LAB: return "UNLOCKS TIER-3 UNITS + SUPERWEAPON CHARGE";
	case BT_TURRET: return "BASIC AUTO-TURRET VS GROUND AND AIR";
	case BT_SPIRE: return "FRONTIER LASER TOWER (NEEDS FULL POWER)";
	case BT_COIL: return "SYNDICATE ARC TOWER (NEEDS FULL POWER)";
	case BT_WALL: return "SOLID WALL - BLOCKS ALL GROUND UNITS";
	case BT_GATE: return "OPENS FOR ALLIES - BLOCKS ENEMIES";
	case BT_SAM: return "ANTI-AIR BATTERY - PRIORITISES ORBITERS";
	default: return "BASE STRUCTURE";
	}
}

static const char *bldg_req(int bt)
{
	switch (bt) {
	case BT_RACK: case BT_WALL: case BT_GATE: return "REQ: MAIN HUB";
	case BT_REFINERY: case BT_CLI: return "REQ: GPU RACK";
	case BT_SILO: return "REQ: REFINERY";
	case BT_TURRET: return "REQ: PROMPT CLI";
	case BT_FOUNDRY: case BT_RADAR: return "REQ: REFINERY";
	case BT_SPIRE: case BT_COIL: case BT_SAM: return "REQ: RADAR";
	case BT_LAB: return "REQ: FOUNDRY + RADAR";
	default: return "";
	}
}

/* Faction-filtered tech tree membership (shown even when still locked). */
static int bldg_in_tech_tree(int team, int bt)
{
	if (bt <= BT_NONE || bt >= BT_COUNT || bt == BT_HUB)
		return 0;
	const struct side *s = &gs.sides[team];
	if (bt == BT_SPIRE)
		return s->faction == FACTION_FRONTIER;
	if (bt == BT_COIL)
		return s->faction == FACTION_SYNDICATE;
	if (gs.camp_active && gs.camp_bmask && !(gs.camp_bmask & (1u << bt)))
		return 0;
	return 1;
}

static int unit_in_tech_tree(int team, int ut)
{
	if (ut < 0 || ut >= UT_COUNT)
		return 0;
	const struct side *s = &gs.sides[team];
	if (ut == UT_JUGGERNAUT)
		return s->faction == FACTION_FRONTIER;
	if (ut == UT_STEALTH)
		return s->faction == FACTION_SYNDICATE;
	if (gs.camp_active && gs.camp_umask && !(gs.camp_umask & (1u << ut)))
		return 0;
	return 1;
}

static const char *unit_help(int ut)
{
	switch (ut) {
	case UT_BOT: return "CHEAP SCOUT INFANTRY - FAST & FRAGILE";
	case UT_SAPPER: return "ROCKET INFANTRY - GOOD VS VEHICLES";
	case UT_ENGINEER: return "CAPTURES ENEMY BLDGS / FULLY REPAIRS ALLIES";
	case UT_HARVESTER: return "AUTO-MINES SHARDS AND RETURNS TO REFINERY";
	case UT_BUGGY: return "FAST RAIDER BUGGY - HARASS & SCOUT";
	case UT_TANK: return "MAIN BATTLE TANK - CORE GROUND FORCE";
	case UT_ARTY: return "LONG-RANGE SIEGE - KEEP IT BACK";
	case UT_JUGGERNAUT: return "FRONTIER HEAVY - SELF-HEALS IN COMBAT";
	case UT_STEALTH: return "SYNDICATE CLOAK TANK - AMBUSH STRIKES";
	case UT_INIT_RIG: return "MOBILE HUB - SELECT + D TO DEPLOY";
	case UT_ORBITER: return "FLYING SCOUT/RAIDER - IGNORES TERRAIN";
	default: return "COMBAT AGENT";
	}
}

static const char *unit_req(int ut)
{
	switch (ut) {
	case UT_BOT: case UT_SAPPER: case UT_ENGINEER: return "FROM: PROMPT CLI";
	case UT_HARVESTER: case UT_BUGGY: case UT_TANK: return "FROM: AGENT FOUNDRY";
	case UT_ARTY: case UT_ORBITER: return "FROM: FOUNDRY + RADAR";
	case UT_JUGGERNAUT: case UT_STEALTH: case UT_INIT_RIG: return "FROM: FOUNDRY + LAB";
	default: return "";
	}
}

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
	ui_lay.row_h = 18.0f * u; /* 12 rows: full visible tech tree incl. locked + gate */
	ui_lay.col_w = (sbw - 22.0f * u) * 0.5f;

	/* Show full faction tech tree; unlocked first, then locked (greyed in draw). */
	ui_lay.n_bldg_btns = 0;
	for (int pass = 0; pass < 2; pass++) {
		for (int bt = 1; bt < BT_COUNT && ui_lay.n_bldg_btns < 16; bt++) {
			if (!bldg_in_tech_tree(team, bt))
				continue;
			int ok = can_build_bldg(team, bt);
			if ((pass == 0 && !ok) || (pass == 1 && ok))
				continue;
			ui_lay.bldg_list[ui_lay.n_bldg_btns] = bt;
			ui_lay.bldg_locked[ui_lay.n_bldg_btns] = !ok;
			ui_lay.n_bldg_btns++;
		}
	}
	ui_lay.n_unit_btns = 0;
	for (int pass = 0; pass < 2; pass++) {
		for (int ut = 0; ut < UT_COUNT && ui_lay.n_unit_btns < 16; ut++) {
			if (!unit_in_tech_tree(team, ut))
				continue;
			int ok = can_build_unit(team, ut);
			if ((pass == 0 && !ok) || (pass == 1 && ok))
				continue;
			ui_lay.unit_list[ui_lay.n_unit_btns] = ut;
			ui_lay.unit_locked[ui_lay.n_unit_btns] = !ok;
			ui_lay.n_unit_btns++;
		}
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
		if (row >= 0 && row < 12) {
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

/* Crisp procedural vector mini-icons for Sidebar Building & AI Agent buttons */
static void draw_bldg_icon(int bt, float cx, float cy, float u, uint32_t accent)
{
	float r = 5.2f * u;
	hud_quad(cx - r - 1.0f * u, cy - r - 1.0f * u, cx + r + 1.0f * u, cy + r + 1.0f * u, 0xc0101622U);
	switch (bt) {
	case BT_RACK: /* Twin server rack blades + green LEDs */
		hud_quad(cx - 4.2f * u, cy - 4.5f * u, cx - 0.6f * u, cy + 4.5f * u, 0xff6e7c94U);
		hud_quad(cx + 0.6f * u, cy - 4.5f * u, cx + 4.2f * u, cy + 4.5f * u, 0xff6e7c94U);
		hud_quad(cx - 3.4f * u, cy - 3.0f * u, cx - 1.4f * u, cy - 1.4f * u, 0xff48ff88U);
		hud_quad(cx + 1.4f * u, cy - 3.0f * u, cx + 3.4f * u, cy - 1.4f * u, 0xff48ff88U);
		break;
	case BT_REFINERY: /* Refinery hopper + smokestack + cyan shard */
		hud_quad(cx - 4.5f * u, cy - 0.5f * u, cx + 4.5f * u, cy + 4.5f * u, 0xff78849aU);
		hud_quad(cx + 1.5f * u, cy - 4.8f * u, cx + 3.8f * u, cy - 0.5f * u, 0xff9aa6bcU);
		hud_quad(cx - 3.4f * u, cy + 0.6f * u, cx - 0.2f * u, cy + 3.4f * u, 0xff38f8c8U);
		break;
	case BT_SILO: /* Domed storage cylinder */
		hud_quad(cx - 3.4f * u, cy - 2.8f * u, cx + 3.4f * u, cy + 4.5f * u, 0xff6e8298U);
		hud_quad(cx - 2.4f * u, cy - 4.4f * u, cx + 2.4f * u, cy - 2.8f * u, 0xff58e8c0U);
		break;
	case BT_CLI: /* Prompt terminal >_ */
		hud_box_outline(cx - 4.6f * u, cy - 4.0f * u, cx + 4.6f * u, cy + 4.0f * u, 1.1f * u, accent);
		hud_line(cx - 3.0f * u, cy - 2.0f * u, cx - 0.6f * u, cy, 1.3f * u, 0xff68ff98U);
		hud_line(cx - 0.6f * u, cy, cx - 3.0f * u, cy + 2.0f * u, 1.3f * u, 0xff68ff98U);
		hud_quad(cx + 0.4f * u, cy + 1.2f * u, cx + 3.2f * u, cy + 2.4f * u, 0xff68ff98U);
		break;
	case BT_FOUNDRY: /* Heavy factory bay + orange furnace */
		hud_quad(cx - 4.8f * u, cy - 2.2f * u, cx + 4.8f * u, cy + 4.6f * u, 0xff748096U);
		hud_quad(cx - 4.8f * u, cy - 4.4f * u, cx - 1.2f * u, cy - 2.2f * u, accent);
		hud_quad(cx - 2.2f * u, cy + 0.4f * u, cx + 2.2f * u, cy + 4.6f * u, 0xffff9838U);
		break;
	case BT_RADAR: /* Dish + sweep beam */
		hud_quad(cx - 3.5f * u, cy + 1.5f * u, cx + 3.5f * u, cy + 4.5f * u, 0xff68748aU);
		hud_line(cx - 4.0f * u, cy - 1.0f * u, cx + 1.5f * u, cy - 4.5f * u, 1.8f * u, accent);
		hud_line(cx, cy + 1.5f * u, cx + 3.8f * u, cy - 3.8f * u, 1.3f * u, 0xff68ff98U);
		break;
	case BT_LAB: /* Tech core cube */
		hud_box_outline(cx - 4.4f * u, cy - 4.4f * u, cx + 4.4f * u, cy + 4.4f * u, 1.3f * u, accent);
		hud_quad(cx - 2.2f * u, cy - 2.2f * u, cx + 2.2f * u, cy + 2.2f * u, 0xffffdf58U);
		break;
	case BT_TURRET: /* Twin-gun turret */
		hud_quad(cx - 3.6f * u, cy + 0.2f * u, cx + 3.6f * u, cy + 4.4f * u, 0xff7c889eU);
		hud_line(cx - 1.6f * u, cy + 0.5f * u, cx - 1.6f * u, cy - 4.6f * u, 1.5f * u, 0xffdce6f8U);
		hud_line(cx + 1.6f * u, cy + 0.5f * u, cx + 1.6f * u, cy - 4.6f * u, 1.5f * u, 0xffdce6f8U);
		break;
	case BT_SPIRE: /* Tall laser spire + glowing crystal */
		hud_line(cx, cy + 4.6f * u, cx, cy - 3.2f * u, 2.8f * u, 0xff4c6282U);
		hud_quad(cx - 2.0f * u, cy - 4.8f * u, cx + 2.0f * u, cy - 1.4f * u, 0xff58f8ffU);
		break;
	case BT_COIL: /* Copper arc coil + lightning tip */
		hud_line(cx, cy + 4.6f * u, cx, cy - 3.5f * u, 2.2f * u, 0xffd87c38U);
		hud_quad(cx - 3.2f * u, cy - 0.4f * u, cx + 3.2f * u, cy + 1.0f * u, 0xffe89448U);
		hud_quad(cx - 1.8f * u, cy - 4.8f * u, cx + 1.8f * u, cy - 2.2f * u, 0xff78f8ffU);
		break;
	case BT_SAM: /* Packet Filter SAM — base pad + twin AA barrels */
		hud_quad(cx - 4.0f * u, cy + 0.8f * u, cx + 4.0f * u, cy + 4.4f * u, 0xff687488U);
		hud_quad(cx - 2.0f * u, cy - 2.2f * u, cx + 2.0f * u, cy + 0.8f * u, accent);
		hud_line(cx - 1.4f * u, cy - 1.0f * u, cx - 1.4f * u, cy - 4.8f * u, 1.5f * u, 0xff58ff98U);
		hud_line(cx + 1.4f * u, cy - 1.0f * u, cx + 1.4f * u, cy - 4.8f * u, 1.5f * u, 0xff58ff98U);
		break;
	case BT_GATE: /* Firewall gate — pillars + open portal */
		hud_quad(cx - 4.6f * u, cy - 3.5f * u, cx - 2.4f * u, cy + 4.0f * u, 0xff8a929eU);
		hud_quad(cx + 2.4f * u, cy - 3.5f * u, cx + 4.6f * u, cy + 4.0f * u, 0xff8a929eU);
		hud_quad(cx - 4.6f * u, cy - 4.6f * u, cx + 4.6f * u, cy - 2.8f * u, accent);
		hud_quad(cx - 1.6f * u, cy - 1.5f * u, cx + 1.6f * u, cy + 2.5f * u, 0xa048f8ffU);
		break;
	case BT_WALL: /* Airgap wall blocks */
		hud_quad(cx - 4.5f * u, cy - 1.5f * u, cx + 4.5f * u, cy + 3.5f * u, 0xff9aa4b4U);
		hud_quad(cx - 4.5f * u, cy - 3.5f * u, cx - 2.0f * u, cy - 1.5f * u, accent);
		hud_quad(cx + 2.0f * u, cy - 3.5f * u, cx + 4.5f * u, cy - 1.5f * u, accent);
		break;
	default:
		hud_quad(cx - 3.5f * u, cy - 3.5f * u, cx + 3.5f * u, cy + 3.5f * u, 0xff586070U);
		break;
	}
}

static void draw_unit_icon(int ut, float cx, float cy, float u, uint32_t accent)
{
	float r = 5.2f * u;
	hud_quad(cx - r - 1.0f * u, cy - r - 1.0f * u, cx + r + 1.0f * u, cy + r + 1.0f * u, 0xc0101622U);
	switch (ut) {
	case UT_BOT: /* Scout droid */
		hud_quad(cx - 2.0f * u, cy - 4.2f * u, cx + 2.0f * u, cy - 1.0f * u, accent);
		hud_quad(cx - 2.6f * u, cy - 0.6f * u, cx + 2.6f * u, cy + 3.8f * u, 0xffb8c6dcU);
		break;
	case UT_SAPPER: /* Anti-armor rocket trooper */
		hud_quad(cx - 1.8f * u, cy - 3.5f * u, cx + 1.8f * u, cy + 3.8f * u, 0xffb8c6dcU);
		hud_line(cx - 4.2f * u, cy - 1.8f * u, cx + 4.4f * u, cy - 3.8f * u, 2.0f * u, 0xffff8840U);
		break;
	case UT_ENGINEER: /* Gold repair/capture cross */
		hud_quad(cx - 1.4f * u, cy - 4.2f * u, cx + 1.4f * u, cy + 4.2f * u, 0xffffdc48U);
		hud_quad(cx - 4.2f * u, cy - 1.4f * u, cx + 4.2f * u, cy + 1.4f * u, 0xffffdc48U);
		break;
	case UT_HARVESTER: /* Scraper rig + cyan crystal hopper */
		hud_quad(cx - 4.4f * u, cy - 2.8f * u, cx + 4.4f * u, cy + 3.8f * u, accent);
		hud_quad(cx - 2.8f * u, cy - 1.4f * u, cx + 2.8f * u, cy + 2.2f * u, 0xff38f8c8U);
		break;
	case UT_BUGGY: /* Fast raider buggy */
		hud_quad(cx - 3.0f * u, cy - 3.6f * u, cx + 3.0f * u, cy + 3.6f * u, accent);
		hud_line(cx, cy, cx, cy - 4.8f * u, 1.4f * u, 0xffffff98U);
		break;
	case UT_TANK: /* Main battle tank + cannon */
		hud_quad(cx - 4.0f * u, cy - 2.8f * u, cx + 4.0f * u, cy + 4.0f * u, 0xff78869cU);
		hud_quad(cx - 2.4f * u, cy - 1.6f * u, cx + 2.4f * u, cy + 2.2f * u, accent);
		hud_line(cx, cy - 1.0f * u, cx, cy - 5.0f * u, 1.8f * u, 0xffe8f0ffU);
		break;
	case UT_ARTY: /* Long-range angled siege barrel */
		hud_quad(cx - 4.0f * u, cy + 0.5f * u, cx + 4.0f * u, cy + 4.2f * u, accent);
		hud_line(cx - 2.5f * u, cy + 1.2f * u, cx + 3.8f * u, cy - 4.5f * u, 2.2f * u, 0xffffc858U);
		break;
	case UT_JUGGERNAUT: /* Heavy twin-cannon juggernaut */
		hud_quad(cx - 4.6f * u, cy - 2.6f * u, cx + 4.6f * u, cy + 4.4f * u, accent);
		hud_line(cx - 1.8f * u, cy - 1.0f * u, cx - 1.8f * u, cy - 5.0f * u, 1.8f * u, 0xffffe478U);
		hud_line(cx + 1.8f * u, cy - 1.0f * u, cx + 1.8f * u, cy - 5.0f * u, 1.8f * u, 0xffffe478U);
		break;
	case UT_STEALTH: /* Sleek stealth delta */
		hud_line(cx, cy - 4.6f * u, cx - 4.2f * u, cy + 3.8f * u, 2.0f * u, 0xffff5870U);
		hud_line(cx, cy - 4.6f * u, cx + 4.2f * u, cy + 3.8f * u, 2.0f * u, 0xffff5870U);
		hud_line(cx - 4.2f * u, cy + 3.8f * u, cx + 4.2f * u, cy + 3.8f * u, 1.6f * u, accent);
		break;
	case UT_ORBITER: /* Inference Orbiter — fuselage + stub wings */
		hud_quad(cx - 4.6f * u, cy - 1.2f * u, cx + 4.6f * u, cy + 1.2f * u, 0xffa8b4c8U);
		hud_quad(cx - 2.2f * u, cy - 2.6f * u, cx + 2.2f * u, cy + 0.4f * u, accent);
		hud_line(cx - 4.8f * u, cy + 0.2f * u, cx - 1.0f * u, cy + 2.8f * u, 1.4f * u, 0xff68ffe0U);
		hud_line(cx + 4.8f * u, cy + 0.2f * u, cx + 1.0f * u, cy + 2.8f * u, 1.4f * u, 0xff68ffe0U);
		hud_quad(cx - 1.0f * u, cy + 2.0f * u, cx + 1.0f * u, cy + 3.6f * u, 0xff48f8ffU);
		break;
	default: /* Init Rig */
		hud_quad(cx - 4.5f * u, cy - 3.6f * u, cx + 4.5f * u, cy + 4.0f * u, accent);
		hud_box_outline(cx - 2.5f * u, cy - 1.8f * u, cx + 2.5f * u, cy + 2.2f * u, 1.2f * u, 0xffffffffU);
		break;
	}
}

/* Draw Veteran (1 gold chevron) or Elite (3 stacked gold chevrons) badge on unit */
static void draw_vet_chevrons(float cx, float cy, int rank, float u)
{
	if (rank <= 0)
		return;
	int cnt = rank >= 2 ? 3 : 1;
	float w = 3.6f * u, h = 2.2f * u;
	hud_quad(cx - w - 1.5f * u, cy - cnt * 2.8f * u - 1.5f * u, cx + w + 1.5f * u, cy + 1.8f * u, 0xc8080c14U);
	for (int k = 0; k < cnt; k++) {
		float y = cy - k * 2.7f * u;
		uint32_t c = (rank >= 2 && k == cnt - 1) ? 0xffffffffU : 0xffffd838U;
		hud_line(cx - w, y, cx, y - h, 1.5f * u, c);
		hud_line(cx, y - h, cx + w, y, 1.5f * u, c);
	}
}

/* Draw selection brackets, health bars, harvester fullness pips & rally lines over 3D battlefield */
static void draw_battlefield_overlays(int pteam, int check_mode)
{
	float u = ui_scale();
	float ts = u; /* hud_text() rounds it to whole pixels */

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
	int sel_u_n = 0, sel_b_n = 0;
	for (int i = 0; i < MAX_UNITS; i++)
		if (gs.units[i].active && gs.units[i].selected && (spec || gs.units[i].team == pteam))
			sel_u_n++;
	for (int i = 0; i < MAX_BLDGS; i++)
		if (gs.bldgs[i].active && gs.bldgs[i].selected && (spec || gs.bldgs[i].team == pteam))
			sel_b_n++;
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active)
			continue;
		int vis = spec || are_allies(pteam, b->team) || (fow_view_at(pteam, b->gx, b->gz) == FOW_VISIBLE);
		if (!vis)
			continue;
		if (!b->selected && b->hp >= b->max_hp && b->build_anim >= 1.0f)
			continue;
		float sx, sy;
		if (!world_to_screen(b->x, b->y + 4.5f, b->z, &sx, &sy) || sx >= cnc_view.vp_w - 4)
			continue;
		float hw = (binfo[b->type].size * 15.0f) * u;
		float hh = hw * 0.72f;
		if (b->build_anim < 1.0f) {
			/* Laser construction scaffold frame & progress bar */
			hud_box_outline(sx - hw, sy - hh, sx + hw, sy + hh, 1.4f * u, 0xb058f8ffU);
			hud_quad(sx - hw, sy + hh + 2.0f * u, sx + hw, sy + hh + 6.0f * u, 0xd00c1018U);
			hud_quad(sx - hw + 1.0f, sy + hh + 3.0f * u,
				 sx - hw + (hw * 2.0f - 2.0f) * b->build_anim, sy + hh + 5.0f * u, 0xff58f8ffU);
			if (!b->selected && b->hp >= b->max_hp)
				continue;
		}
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
		if (b->selected && sel_b_n == 1 && sel_u_n == 0) {
			const char *nm = binfo[b->type].short_name;
			float nw = text_w(nm, ts * 0.78f);
			float nx = sx - nw * 0.5f, ny = sy + hh + 3.0f * u;
			hud_quad(nx - 3.0f * u, ny, nx + nw + 3.0f * u, ny + 11.0f * u, 0xb00c1018U);
			hud_text(nx, ny + 1.5f * u, ts * 0.78f, 0xfff0fff4U, nm);
		}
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
		if (!un->selected && un->hp >= un->max_hp && un->rank == 0)
			continue;
		float sx, sy;
		if (!world_to_screen(un->x, un->y + 2.6f, un->z, &sx, &sy) || sx >= cnc_view.vp_w - 4)
			continue;
		float r = (uinfo[un->type].rad * 5.2f + 5.0f) * u;
		if (un->rank > 0)
			draw_vet_chevrons(sx + r - 1.0f * u, sy + r - 1.5f * u, un->rank, u);
		if (!un->selected && un->hp >= un->max_hp)
			continue;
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
			if (un->rank > 0) {
				hud_text(sx - r, sy - r - 15.0f * u, ts * 0.80f, 0xffffdf48U,
					 un->rank >= 2 ? "ELITE" : "VET");
			}
			/* Single-unit select: compact name under the brackets */
			if (sel_u_n == 1 && sel_b_n == 0) {
				const char *nm = uinfo[un->type].short_name;
				float nw = text_w(nm, ts * 0.78f);
				float nx = sx - nw * 0.5f;
				float ny = sy + r + (un->type == UT_HARVESTER ? 7.0f : 2.0f) * u;
				hud_quad(nx - 3.0f * u, ny, nx + nw + 3.0f * u, ny + 11.0f * u, 0xb00c1018U);
				hud_text(nx, ny + 1.5f * u, ts * 0.78f, 0xfff0fff4U, nm);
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

/* Compact selection / hover name readout (bottom-left of battlefield viewport). */
static void draw_selection_name_chip(int pteam, int check_mode)
{
	if (check_mode)
		return;
	float u = ui_scale();
	float ts = u; /* hud_text() rounds it to whole pixels */
	char line[72];
	int n_u = 0, n_b = 0, type_counts[UT_COUNT];
	int first_uid = -1, first_bid = -1, dominant = -1, dom_n = 0;
	memset(type_counts, 0, sizeof(type_counts));

	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *un = &gs.units[i];
		if (!un->active || !un->selected)
			continue;
		if (!gs.player_ai && un->team != pteam)
			continue;
		if (first_uid < 0)
			first_uid = i;
		type_counts[un->type]++;
		n_u++;
	}
	for (int t = 0; t < UT_COUNT; t++) {
		if (type_counts[t] > dom_n) {
			dom_n = type_counts[t];
			dominant = t;
		}
	}
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active || !b->selected)
			continue;
		if (!gs.player_ai && b->team != pteam)
			continue;
		if (first_bid < 0)
			first_bid = i;
		n_b++;
	}

	line[0] = 0;
	if (n_u == 1 && n_b == 0) {
		const struct unit *un = &gs.units[first_uid];
		const char *rank = un->rank >= 2 ? " ELITE" : un->rank == 1 ? " VET" : "";
		cnc_fmt(line, sizeof(line), "%s%s", uinfo[un->type].short_name, rank);
	} else if (n_u > 1 && n_b == 0) {
		if (dom_n == n_u)
			cnc_fmt(line, sizeof(line), "%dX %s", n_u, uinfo[dominant].short_name);
		else
			cnc_fmt(line, sizeof(line), "%d UNITS, %dX %s", n_u, dom_n, uinfo[dominant].short_name);
	} else if (n_u == 0 && n_b == 1) {
		cnc_fmt(line, sizeof(line), "%s", binfo[gs.bldgs[first_bid].type].short_name);
	} else if (n_u == 0 && n_b > 1) {
		cnc_fmt(line, sizeof(line), "%d STRUCTURES", n_b);
	} else if (n_u > 0 && n_b > 0) {
		cnc_fmt(line, sizeof(line), "%d UNITS, %d BLDGS", n_u, n_b);
	}

	/* Hover hint while pointing (only if nothing selected, or hover is a different target) */
	int show_hover = 0;
	char hover[48];
	hover[0] = 0;
	if (gs.hover_uid >= 0 && gs.hover_uid < MAX_UNITS && gs.units[gs.hover_uid].active) {
		const struct unit *hu = &gs.units[gs.hover_uid];
		if (!hu->selected || n_u != 1 || first_uid != gs.hover_uid) {
			cnc_fmt(hover, sizeof(hover), "%s", uinfo[hu->type].short_name);
			show_hover = 1;
		}
	} else if (gs.hover_bid >= 0 && gs.hover_bid < MAX_BLDGS && gs.bldgs[gs.hover_bid].active) {
		const struct bldg *hb = &gs.bldgs[gs.hover_bid];
		if (!hb->selected || n_b != 1 || first_bid != gs.hover_bid) {
			cnc_fmt(hover, sizeof(hover), "%s", binfo[hb->type].short_name);
			show_hover = 1;
		}
	}

	if (!line[0] && !show_hover)
		return;

	float y = (float)cnc_view.h - 28.0f * u;
	if (line[0]) {
		float tw = text_w(line, ts * 0.88f) + 14.0f * u;
		float x = 8.0f * u;
		hud_quad(x, y, x + tw, y + 16.0f * u, 0xc0101620U);
		hud_box_outline(x, y, x + tw, y + 16.0f * u, 1.0f * u, 0xff68ff98U);
		hud_text(x + 6.0f * u, y + 3.5f * u, ts * 0.88f, 0xffe8fff0U, line);
		/* Tiny role under single-unit select */
		if (n_u == 1 && n_b == 0) {
			const char *role = uinfo[gs.units[first_uid].type].role;
			float rw = text_w(role, ts * 0.72f) + 10.0f * u;
			hud_quad(x, y - 12.0f * u, x + rw, y - 1.0f * u, 0xa00c1018U);
			hud_text(x + 5.0f * u, y - 10.0f * u, ts * 0.72f, 0xff98b4d0U, role);
		}
	}
	if (show_hover) {
		float tw = text_w(hover, ts * 0.82f) + 12.0f * u;
		float hx = (float)gs.mx + 14.0f * u;
		float hy = (float)gs.my + 18.0f * u;
		if (hx + tw > (float)cnc_view.vp_w - 4.0f * u)
			hx = (float)cnc_view.vp_w - tw - 4.0f * u;
		if (hy + 14.0f * u > (float)cnc_view.h - 4.0f * u)
			hy = (float)gs.my - 20.0f * u;
		hud_quad(hx, hy, hx + tw, hy + 14.0f * u, 0xb0141c28U);
		hud_box_outline(hx, hy, hx + tw, hy + 14.0f * u, 1.0f * u, 0xffc8d6ecU);
		hud_text(hx + 5.0f * u, hy + 2.5f * u, ts * 0.82f, 0xfff0f4ffU, hover);
	}
}

/* Word-wrapped text at most max_w wide; returns the y below its last line */
static float hud_text_wrap(float x, float y, float sc, float max_w, float line_h, uint32_t argb, const char *t)
{
	char line[72];
	int max_c = (int)(max_w / text_face(sc).adv);
	if (max_c > (int)sizeof(line) - 1)
		max_c = (int)sizeof(line) - 1;
	if (max_c < 1)
		max_c = 1;
	while (*t) {
		int n = 0, brk = 0;
		while (t[n] && n < max_c) {
			if (t[n] == ' ')
				brk = n;
			n++;
		}
		if (t[n] && t[n] != ' ' && brk > 0)
			n = brk;
		for (int i = 0; i < n; i++)
			line[i] = t[i];
		line[n] = 0;
		hud_text(x, y, sc, argb, line);
		y += line_h;
		t += n;
		while (*t == ' ')
			t++;
	}
	return y;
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
	float ts = u; /* hud_text() rounds it to whole pixels */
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
			float bl = unit_is_air(un->type) ? 1.9f * u : 1.2f * u;
			hud_quad(px - bl, pz - bl, px + bl, pz + bl, uc);
			if (unit_is_air(un->type))
				hud_box_outline(px - bl - 0.8f * u, pz - bl - 0.8f * u, px + bl + 0.8f * u, pz + bl + 0.8f * u,
						1.0f * u, 0xa0ffffffU);
		}
		/* White camera focus rectangle on minimap (scales dynamically with zoom!) */
		{
			float cx = mx0 + (cam.tx / CELL) * cs, cz = my0 + (cam.tz / CELL) * cs;
			float rw = (cam.dist * 0.13f) * cs, rh = (cam.dist * 0.10f) * cs;
			hud_box_outline(cx - rw, cz - rh, cx + rw, cz + rh, 1.0f * u, 0xd0ffffffU);
		}
		/* Pulsing Combat / Superweapon Alert Radar Ping Rings */
		if (gs.alert_ping_t > 0.0f && !check_mode) {
			float px = mx0 + (gs.alert_x / CELL) * cs;
			float pz = my0 + (gs.alert_z / CELL) * cs;
			for (int ring = 0; ring < 2; ring++) {
				float ph = (4.5f - gs.alert_ping_t) * 1.9f + ring * 0.5f;
				ph = ph - (float)(int)ph;
				float rr = (3.0f + ph * 16.0f) * u;
				uint32_t a = (uint32_t)((1.0f - ph) * 235.0f);
				uint32_t rcol = (a << 24) | (ring == 0 ? 0xff4838U : 0xffdf48U);
				hud_box_outline(px - rr, pz - rr, px + rr, pz + rr, 1.5f * u, rcol);
			}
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
	ui_lay.tip_stats[0] = 0;
	ui_lay.tip_desc[0] = 0;
	struct ui_hit hov = ui_hit_test(gs.mx, gs.my);
	if (hov.kind == 2) {
		str_copy(ui_lay.tip_title, "REPAIR STRUCTURE", sizeof(ui_lay.tip_title));
		str_copy(ui_lay.tip_stats, "CLICK OWN BUILDING TO TOGGLE", sizeof(ui_lay.tip_stats));
		str_copy(ui_lay.tip_desc, "SPENDS TOKENS TO RESTORE HP OVER TIME", sizeof(ui_lay.tip_desc));
	} else if (hov.kind == 3) {
		str_copy(ui_lay.tip_title, "SELL STRUCTURE", sizeof(ui_lay.tip_title));
		str_copy(ui_lay.tip_stats, "CLICK OWN BUILDING TO DEMOLISH", sizeof(ui_lay.tip_stats));
		str_copy(ui_lay.tip_desc, "REFUNDS 50% OF THE BUILD COST IN TOKENS", sizeof(ui_lay.tip_desc));
	} else if (hov.kind == 4) {
		str_copy(ui_lay.tip_title, ps->faction == FACTION_FRONTIER ? "GIT PUSH --FORCE" : "KILL -9 OOM STRIKE", sizeof(ui_lay.tip_title));
		if (!ps->has_lab) {
			str_copy(ui_lay.tip_stats, "REQ: WEIGHT LAB", sizeof(ui_lay.tip_stats));
			str_copy(ui_lay.tip_desc, "MAP-WIDE SUPERWEAPON - BUILT AT THE LAB", sizeof(ui_lay.tip_desc));
		} else if (ps->super_ready) {
			str_copy(ui_lay.tip_stats, "READY - CLICK TARGET ON MAP", sizeof(ui_lay.tip_stats));
			str_copy(ui_lay.tip_desc, "DEVASTATING AREA STRIKE ON THE TARGET ZONE", sizeof(ui_lay.tip_desc));
		} else {
			cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats), "CHARGING %d%%",
				(int)(ps->super_prog * 100.0f / SUPER_CHARGE_TIME));
			str_copy(ui_lay.tip_desc, "CHARGES AUTOMATICALLY WHILE LAB IS ONLINE", sizeof(ui_lay.tip_desc));
		}
	}

	float gx0 = sbx + 16.0f * u;
	for (int r = 0; r < ui_lay.n_bldg_btns && r < 12; r++) {
		int bt = ui_lay.bldg_list[r];
		int locked = ui_lay.bldg_locked[r];
		float bx0 = gx0, bx1 = bx0 + ui_lay.col_w;
		float by0 = ui_lay.grid_y0 + r * (ui_lay.row_h + 2.0f * u), by1 = by0 + ui_lay.row_h;
		int building_this = (!locked && ps->b_queue == bt);
		int is_hov = (hov.kind == 5 && hov.id == bt);
		hud_quad(bx0, by0, bx1, by1, locked ? 0xff12151cU : is_hov ? 0xff2c384eU : 0xff1e2432U);
		if (building_this) {
			float f = ps->b_ready ? 1.0f : (ps->b_prog / (float)binfo[bt].cost);
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx0 + (bx1 - bx0 - 2.0f) * f, by1 - 1.0f,
				 ps->b_ready ? 0x9040b858U : 0x802884c8U);
		}
		hud_box_outline(bx0, by0, bx1, by1, 1.0f * u,
				locked ? 0xff2a303cU :
				(building_this && ps->b_ready) ? 0xff68ff88U : is_hov ? 0xffffdc68U : 0xff445066U);
		draw_bldg_icon(bt, bx1 - 7.5f * u, (by0 + by1) * 0.5f, u, locked ? 0xff4a5568U : accent);
		if (locked)
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx1 - 1.0f, by1 - 1.0f, 0x6610141cU);
		hud_text(bx0 + 3.0f * u, by0 + 1.0f * u, ts * 0.80f, locked ? 0xff6a7488U : 0xfff0f4ffU, binfo[bt].short_name);
		if (locked)
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.72f, 0xff8896acU, "LOCKED");
		else if (building_this && ps->b_ready)
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.78f, 0xff78ff90U, "READY!");
		else if (building_this && ps->b_paused)
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.78f, 0xffffb848U, "HOLD");
		else {
			cnc_fmt(buf, sizeof(buf), "%dT", binfo[bt].cost);
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.78f, 0xff58e8c0U, buf);
		}
		if (is_hov) {
			str_copy(ui_lay.tip_title, binfo[bt].name, sizeof(ui_lay.tip_title));
			if (locked)
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats), "LOCKED  %s", bldg_req(bt));
			else if (binfo[bt].range > 1.0f)
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats),
					"%dT  PWR:%s%d  DMG:%d  %s",
					binfo[bt].cost, binfo[bt].power >= 0 ? "+" : "", binfo[bt].power,
					binfo[bt].dmg, bldg_req(bt));
			else if (binfo[bt].storage > 0)
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats),
					"%dT  PWR:%s%d  STORE:+%d  %s",
					binfo[bt].cost, binfo[bt].power >= 0 ? "+" : "", binfo[bt].power,
					binfo[bt].storage, bldg_req(bt));
			else
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats),
					"%dT  PWR:%s%d  %s",
					binfo[bt].cost, binfo[bt].power >= 0 ? "+" : "", binfo[bt].power,
					bldg_req(bt));
			str_copy(ui_lay.tip_desc, bldg_help(bt), sizeof(ui_lay.tip_desc));
		}
	}

	for (int r = 0; r < ui_lay.n_unit_btns && r < 12; r++) {
		int ut = ui_lay.unit_list[r];
		int locked = ui_lay.unit_locked[r];
		float bx0 = gx0 + ui_lay.col_w + 2.0f * u, bx1 = bx0 + ui_lay.col_w;
		float by0 = ui_lay.grid_y0 + r * (ui_lay.row_h + 2.0f * u), by1 = by0 + ui_lay.row_h;
		int qcnt = locked ? 0 : ps->u_qcount[ut];
		int active_u = (!locked && ps->u_active == ut && qcnt > 0);
		int is_hov = (hov.kind == 6 && hov.id == ut);
		hud_quad(bx0, by0, bx1, by1, locked ? 0xff12151cU : is_hov ? 0xff2c384eU : 0xff1e2432U);
		if (active_u) {
			float f = ps->u_prog / (float)uinfo[ut].cost;
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx0 + (bx1 - bx0 - 2.0f) * f, by1 - 1.0f, 0x80c88828U);
		}
		hud_box_outline(bx0, by0, bx1, by1, 1.0f * u,
				locked ? 0xff2a303cU : active_u ? 0xffffc848U : is_hov ? 0xffffdc68U : 0xff445066U);
		draw_unit_icon(ut, bx1 - 7.5f * u, (by0 + by1) * 0.5f, u, locked ? 0xff4a5568U : accent);
		if (locked)
			hud_quad(bx0 + 1.0f, by0 + 1.0f, bx1 - 1.0f, by1 - 1.0f, 0x6610141cU);
		hud_text(bx0 + 3.0f * u, by0 + 1.0f * u, ts * 0.80f, locked ? 0xff6a7488U : 0xfff0f4ffU, uinfo[ut].short_name);
		if (locked) {
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.72f, 0xff8896acU, "LOCKED");
		} else if (qcnt > 0) {
			cnc_fmt(buf, sizeof(buf), "%dT X%d", uinfo[ut].cost, qcnt);
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.78f, 0xffffdf68U, buf);
		} else {
			cnc_fmt(buf, sizeof(buf), "%dT", uinfo[ut].cost);
			hud_text(bx0 + 3.0f * u, by0 + 9.0f * u, ts * 0.78f, 0xff58e8c0U, buf);
		}
		if (is_hov) {
			str_copy(ui_lay.tip_title, uinfo[ut].name, sizeof(ui_lay.tip_title));
			if (locked)
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats), "LOCKED  %s", unit_req(ut));
			else if (uinfo[ut].dmg > 0)
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats),
					"%dT  HP:%d  DMG:%d  %s%s",
					uinfo[ut].cost, uinfo[ut].hp, uinfo[ut].dmg,
					unit_is_air(ut) ? "AIR  " : "", unit_req(ut));
			else
				cnc_fmt(ui_lay.tip_stats, sizeof(ui_lay.tip_stats),
					"%dT  HP:%d  %s", uinfo[ut].cost, uinfo[ut].hp, unit_req(ut));
			str_copy(ui_lay.tip_desc, unit_help(ut), sizeof(ui_lay.tip_desc));
		}
	}

	/* 7. Bottom Sidebar Info / Hover Tooltip Footer (3 lines when hovering) */
	int tip_on = ui_lay.tip_title[0] != 0;
	float tip_h = tip_on ? 56.0f * u : 42.0f * u;
	float fy0 = H - tip_h;
	hud_quad(sbx + 6.0f * u, fy0, W - 4.0f * u, H - 4.0f * u, tip_on ? 0xff121a28U : 0xff0c1018U);
	hud_box_outline(sbx + 6.0f * u, fy0, W - 4.0f * u, H - 4.0f * u, 1.0f * u,
			tip_on ? 0xffffdc68U : 0xff3e485cU);
	if (tip_on) {
		hud_text(sbx + 10.0f * u, fy0 + 4.0f * u, ts * 0.85f, 0xffffe488U, ui_lay.tip_title);
		hud_text(sbx + 10.0f * u, fy0 + 18.0f * u, ts * 0.78f, 0xff58e8c0U, ui_lay.tip_stats);
		hud_text_wrap(sbx + 10.0f * u, fy0 + 32.0f * u, ts * 0.80f, W - sbx - 15.0f * u, 9.0f * u, 0xffd0dcf0U,
			      ui_lay.tip_desc);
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
			cnc_fmt(buf, sizeof(buf), "SPECTATOR %s (%dx%d) | M:MENU  TAB:P%d  C:AUTOCAM %s  P:PLAY",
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
			cnc_fmt(buf, sizeof(buf), "%s | %s %dx%d [M:MENU  F3:MAP  F4:SIZE  F5:4P  P:SPEC]",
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

		if (gs.camp_active && gs.victory == 0 && !gs.briefing_open) {
			char obuf[72];
			const char *olab = camp_obj_label(gs.camp_obj, gs.camp_obj_arg);
			if (gs.camp_obj == CAMP_OBJ_SURVIVE) {
				int sec = (int)(gs.camp_survive_left + 0.99f);
				cnc_fmt(obuf, sizeof(obuf), "OP %s  |  HOLD %d:%02d",
					camp_missions[gs.camp_side][gs.camp_mission].code, sec / 60, sec % 60);
			} else if (gs.camp_obj == CAMP_OBJ_CAPTURE) {
				cnc_fmt(obuf, sizeof(obuf), "OP %s  |  CAPTURED %d/%d",
					camp_missions[gs.camp_side][gs.camp_mission].code,
					gs.camp_obj_count, gs.camp_obj_arg);
			} else {
				cnc_fmt(obuf, sizeof(obuf), "OP %s  |  %s",
					camp_missions[gs.camp_side][gs.camp_mission].code, olab);
			}
			float ow = text_w(obuf, ts * 0.85f) + 16.0f * u;
			hud_quad(8.0f * u, 30.0f * u + top_h, 8.0f * u + ow, 48.0f * u + top_h, 0xc0101824U);
			hud_box_outline(8.0f * u, 30.0f * u + top_h, 8.0f * u + ow, 48.0f * u + top_h, 1.0f * u, 0xff58e8ffU);
			hud_text(14.0f * u, 34.0f * u + top_h, ts * 0.85f, 0xffb8f0ffU, obuf);
		}

		if (gs.victory != 0) {
			char vbuf[80];
			const char *vmsg;
			const char *vhint;
			if (spec) {
				if (gs.team_mode == TEAM_MODE_2V2 && gs.num_teams == 4)
					cnc_fmt(vbuf, sizeof(vbuf), "%s COALITION VICTORIOUS!",
						(gs.winner_team & 1) ? "EAST (NE+SE)" : "WEST (SW+NW)");
				else
					cnc_fmt(vbuf, sizeof(vbuf), "PLAYER %d (%s) VICTORIOUS!",
						gs.winner_team + 1, side_corner_tag(gs.winner_team));
				vmsg = vbuf;
				vhint = "F1/F2:NEW MATCH   F3:MAP   F4:SIZE (128/192/256)   F5:PLAYERS/2V2";
			} else if (gs.camp_active) {
				vmsg = gs.victory > 0 ? "MISSION ACCOMPLISHED - OBJECTIVE COMPLETE!" :
							"MISSION FAILED - RETREAT TO OPS ROOM!";
				vhint = gs.victory > 0 ? "M:OPS ROOM (NEXT MISSION UNLOCKED)   ENTER:RETRY" :
							 "M:OPS ROOM   ENTER:RETRY MISSION";
			} else {
				vmsg = gs.victory > 0 ? "MISSION ACCOMPLISHED - REPOSITORY MERGED!" :
							"MERGE CONFLICT FATAL - INFRASTRUCTURE LOST!";
				vhint = "F1/F2:NEW MATCH   F3:MAP   F4:SIZE (128/192/256)   F5:PLAYERS/2V2";
			}
			float tw = text_w(vmsg, ts * 1.25f) + 32.0f * u;
			float tw2 = text_w(vhint, ts * 0.85f) + 32.0f * u;
			if (tw2 > tw) tw = tw2;
			float tx = (cnc_view.vp_w - tw) * 0.5f, ty = H * 0.44f;
			uint32_t vc = (spec || gs.victory > 0) ? 0xff48ff88U : 0xffff4038U;
			hud_quad(tx, ty, tx + tw, ty + 42.0f * u, 0xe80c1220U);
			hud_box_outline(tx, ty, tx + tw, ty + 42.0f * u, 2.0f * u, vc);
			hud_text(tx + 16.0f * u, ty + 9.0f * u, ts * 1.25f, (spec || gs.victory > 0) ? 0xff78ffa8U : 0xffff6858U, vmsg);
			hud_text(tx + 16.0f * u, ty + 26.0f * u, ts * 0.85f, 0xffd0dcf0U, vhint);
		}

		if (gs.briefing_open) {
			float bw = 520.0f * u, bh = 210.0f * u;
			if (bw > (float)cnc_view.vp_w - 24.0f * u) bw = (float)cnc_view.vp_w - 24.0f * u;
			float bx0 = ((float)cnc_view.vp_w - bw) * 0.5f, by0 = H * 0.28f;
			uint32_t ac = gs.sides[0].faction == FACTION_FRONTIER ? 0xff38e8ffU : 0xffff4840U;
			hud_quad(0, 0, W, H, 0x66060a12U);
			hud_quad(bx0, by0, bx0 + bw, by0 + bh, 0xf0101828U);
			hud_box_outline(bx0, by0, bx0 + bw, by0 + bh, 2.0f * u, ac);
			hud_text(bx0 + 16.0f * u, by0 + 14.0f * u, ts * 1.15f, 0xffffffffU, "MISSION BRIEFING");
			hud_text(bx0 + 16.0f * u, by0 + 36.0f * u, ts * 1.05f, ac, gs.brief_title);
			hud_text(bx0 + 16.0f * u, by0 + 64.0f * u, ts * 0.90f, 0xffd0dcf0U, gs.brief_l1);
			hud_text(bx0 + 16.0f * u, by0 + 84.0f * u, ts * 0.90f, 0xffd0dcf0U, gs.brief_l2);
			hud_text(bx0 + 16.0f * u, by0 + 104.0f * u, ts * 0.90f, 0xffd0dcf0U, gs.brief_l3);
			hud_text(bx0 + 16.0f * u, by0 + 136.0f * u, ts * 0.88f, 0xffffe488U,
				 camp_obj_label(gs.camp_obj, gs.camp_obj_arg));
			hud_text(bx0 + 16.0f * u, by0 + bh - 28.0f * u, ts * 0.90f, 0xff98ffa8U,
				 "ENTER / CLICK  -  BEGIN OPERATION");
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
		hud_text(x + 9.0f * u, y - 4.0f * u, u * 0.85f, col,
			 ctype == CURSOR_SELL ? "SELL" : ctype == CURSOR_REPAIR ? "FIX" : "MERGE");
	} else {
		/* Classic crisp tactical pointer arrow with dark outline */
		hud_line(x + 1.0f, y + 1.0f, x + 11.0f * u, y + 11.0f * u, 3.2f * u, 0xd0000000U);
		hud_line(x, y, x + 10.0f * u, y + 10.0f * u, 2.0f * u, 0xff78ff98U);
		hud_line(x, y, x + 9.5f * u, y + 2.5f * u, 2.0f * u, 0xffffffffU);
		hud_line(x, y, x + 2.5f * u, y + 9.5f * u, 2.0f * u, 0xffffffffU);
	}
}

/* =========================================================================
 * INTERACTIVE SKIRMISH COMMAND MENU (Live 3D Backdrop + Tactical Preview)
 * ========================================================================= */
struct menu_cfg {
	int faction;
	int map_id;
	int map_n;
	int players;
	int team_mode;
	int diff;
	uint32_t seed;
	int mode; /* 0=skirmish, 1=campaign */
	int camp_side;
	int camp_mission;
};

static int menu_btn(float x0, float y0, float x1, float y1, int mx, int my,
		    int do_draw, int sel, uint32_t accent, const char *label, float ts, float u)
{
	int hov = (mx >= x0 && mx <= x1 && my >= y0 && my <= y1);
	if (do_draw) {
		uint32_t bg = sel ? 0xe81c3048U : hov ? 0xe0243044U : 0xd8121824U;
		uint32_t brd = sel ? accent : hov ? 0xffffdf68U : 0xff44526aU;
		uint32_t tc = sel ? 0xffffffffU : hov ? 0xfffff0b0U : 0xffc8d6ecU;
		hud_quad(x0, y0, x1, y1, bg);
		if (sel)
			hud_quad(x0 + 2.0f * u, y1 - 3.2f * u, x1 - 2.0f * u, y1 - 1.2f * u, accent);
		hud_box_outline(x0, y0, x1, y1, sel ? 1.6f * u : 1.0f * u, brd);
		float tw = text_w(label, ts);
		float tx = (x0 + x1 - tw) * 0.5f;
		float ty = (y0 + y1 - 9.0f * text_face(ts).k) * 0.5f;
		hud_text(tx, ty, ts, tc, label);
	}
	return hov;
}

static const char *map_title_by_id(int id)
{
	switch (((id - 1) % 5) + 1) {
	case 1: return "1: SILICON CROSSING";
	case 2: return "2: DARK FIBER CANYON";
	case 3: return "3: MERGE CRATER";
	case 4: return "4: QUADRANT NEXUS";
	default: return "5: TWIN FORKS BASIN";
	}
}

/* Immediate-mode draw + click handler:
 * returns 0=none, 1=DEPLOY SKIRMISH, 2=SPECTATE, 3=RESUME, 4=QUIT,
 *         5=DEPLOY CAMPAIGN MISSION, 10=CFG CHANGED */
static int skirmish_menu_ui(struct menu_cfg *mc, int mx, int my, int do_draw, int do_click)
{
	float W = (float)cnc_view.w, H = (float)cnc_view.h;
	float u = ui_scale();
	float ts = u; /* hud_text() rounds it to whole pixels */
	float pw = 576.0f * u, ph = 392.0f * u;
	if (pw > W - 24.0f * u) pw = W - 24.0f * u;
	float px0 = (W - pw) * 0.5f, py0 = (H - ph) * 0.5f;
	float px1 = px0 + pw, py1 = py0 + ph;
	if (mc->mode == 1)
		mc->faction = (mc->camp_side == CAMP_SYNDICATE) ? FACTION_SYNDICATE : FACTION_FRONTIER;
	uint32_t fac_col = mc->faction == FACTION_FRONTIER ? 0xff38e8ffU : 0xffff4840U;
	int ret = 0;
	char buf[96];

	if (do_draw) {
		/* Subtle dark vignette + main armored glass console */
		hud_quad(0, 0, W, H, 0x58060a12U);
		hud_quad(px0, py0, px1, py1, 0xe40c121eU);
		hud_quad(px0, py0, px1, py0 + 44.0f * u, 0xf0141e30U);
		hud_quad(px0, py0 + 43.0f * u, px1, py0 + 45.0f * u, fac_col);
		hud_box_outline(px0, py0, px1, py1, 2.0f * u, fac_col);

		hud_text(px0 + 16.0f * u, py0 + 9.0f * u, ts * 1.30f, 0xffffffffU,
			 mc->mode == 1 ? "COMMIT WARS  //  OPERATIONS CAMPAIGN" :
					 "COMMIT WARS  //  SKIRMISH COMMAND");
		hud_text(px0 + 16.0f * u, py0 + 27.0f * u, ts * 0.80f, 0xff98b4d8U,
			 mc->mode == 1 ? "SELECT ARC & MISSION  |  ENTER: DEPLOY OP   ESC: QUIT" :
					 "CONFIGURE FACTION, THEATRE & ALLIANCES  |  ENTER: DEPLOY   P: SPECTATE");
	}

	float lx = px0 + 16.0f * u;
	float lw = 348.0f * u;

	/* Mode tabs: Skirmish / Campaign */
	{
		float ty0 = py0 + 50.0f * u;
		float tw = (lw - 6.0f * u) * 0.5f;
		if (menu_btn(lx, ty0, lx + tw, ty0 + 22.0f * u, mx, my, do_draw,
			     mc->mode == 0, fac_col, "SKIRMISH", ts * 0.85f, u) && do_click) {
			mc->mode = 0;
			ret = 10;
		}
		if (menu_btn(lx + tw + 6.0f * u, ty0, lx + lw, ty0 + 22.0f * u, mx, my, do_draw,
			     mc->mode == 1, fac_col, "CAMPAIGN", ts * 0.85f, u) && do_click) {
			mc->mode = 1;
			ret = 10;
		}
	}

	if (mc->mode == 1) {
		float ry = py0 + 80.0f * u;
		if (do_draw)
			hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "OPERATIONS ARC");
		ry += 12.0f * u;
		{
			float hw = (lw - 6.0f * u) * 0.5f;
			if (menu_btn(lx, ry, lx + hw, ry + 26.0f * u, mx, my, do_draw,
				     mc->camp_side == CAMP_FRONTIER, 0xff38e8ffU, "FRONTIER OPS", ts * 0.85f, u) && do_click) {
				mc->camp_side = CAMP_FRONTIER;
				mc->faction = FACTION_FRONTIER;
				if (mc->camp_mission >= camp_progress[mc->camp_side])
					mc->camp_mission = camp_progress[mc->camp_side] - 1;
				if (mc->camp_mission < 0) mc->camp_mission = 0;
				ret = 10;
			}
			if (menu_btn(lx + hw + 6.0f * u, ry, lx + lw, ry + 26.0f * u, mx, my, do_draw,
				     mc->camp_side == CAMP_SYNDICATE, 0xffff4840U, "SYNDICATE OPS", ts * 0.85f, u) && do_click) {
				mc->camp_side = CAMP_SYNDICATE;
				mc->faction = FACTION_SYNDICATE;
				if (mc->camp_mission >= camp_progress[mc->camp_side])
					mc->camp_mission = camp_progress[mc->camp_side] - 1;
				if (mc->camp_mission < 0) mc->camp_mission = 0;
				ret = 10;
			}
		}
		ry = py0 + 130.0f * u;
		if (do_draw)
			hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "MISSION SELECT");
		ry += 12.0f * u;
		for (int mi = 0; mi < CAMP_MISSIONS; mi++) {
			const struct camp_mission *cm = &camp_missions[mc->camp_side][mi];
			int unlocked = camp_mission_unlocked(mc->camp_side, mi);
			float by0 = ry + mi * 34.0f * u;
			cnc_fmt(buf, sizeof(buf), "%s  %s", cm->code, unlocked ? cm->title : "LOCKED");
			if (menu_btn(lx, by0, lx + lw, by0 + 30.0f * u, mx, my, do_draw,
				     unlocked && mc->camp_mission == mi, unlocked ? fac_col : 0xff445066U,
				     buf, ts * 0.82f, u) && do_click && unlocked) {
				mc->camp_mission = mi;
				ret = 10;
			}
		}
		/* Right panel: selected briefing */
		float rx = px0 + 382.0f * u;
		const struct camp_mission *sel = &camp_missions[mc->camp_side][mc->camp_mission];
		if (do_draw) {
			hud_text(rx, py0 + 56.0f * u, ts * 0.82f, 0xff88a4c8U, "BRIEFING PREVIEW");
			hud_quad(rx, py0 + 70.0f * u, px1 - 16.0f * u, py1 - 70.0f * u, 0xff080e16U);
			hud_box_outline(rx, py0 + 70.0f * u, px1 - 16.0f * u, py1 - 70.0f * u, 1.4f * u, fac_col);
			hud_text(rx + 8.0f * u, py0 + 80.0f * u, ts * 0.95f, fac_col, sel->title);
			const char *brief[3] = {sel->brief1, sel->brief2, sel->brief3};
			float tw = px1 - 16.0f * u - rx - 16.0f * u, ty = py0 + 104.0f * u;
			for (int k = 0; k < 3; k++)
				ty = hud_text_wrap(rx + 8.0f * u, ty, ts * 0.78f, tw, 12.0f * u, 0xffc8d6ecU, brief[k]) + 5.0f * u;
			ty = hud_text_wrap(rx + 8.0f * u, ty + 5.0f * u, ts * 0.82f, tw, 12.0f * u, 0xffffe488U,
					   camp_obj_label(sel->obj, sel->obj_arg)) + 8.0f * u;
			cnc_fmt(buf, sizeof(buf), "MAP %d  |  AI %s", sel->map_id,
				sel->ai_diff == 2 ? "HARD" : sel->ai_diff == 0 ? "EASY" : "NORMAL");
			hud_text(rx + 8.0f * u, ty, ts * 0.78f, 0xff7890b0U, buf);
			cnc_fmt(buf, sizeof(buf), "PROGRESS %d/%d", camp_progress[mc->camp_side], CAMP_MISSIONS);
			hud_text(rx + 8.0f * u, ty + 18.0f * u, ts * 0.78f, 0xff98ffa8U, buf);
		}
		float by0 = py1 - 54.0f * u, by1 = py1 - 14.0f * u;
		if (gs.match_started) {
			if (menu_btn(lx, by0, lx + 240.0f * u, by1, mx, my, do_draw,
				     1, 0xff48ff88U, "DEPLOY OP (ENTER)", ts * 0.90f, u) && do_click)
				ret = 5;
			if (menu_btn(lx + 246.0f * u, by0, lx + 380.0f * u, by1, mx, my, do_draw,
				     0, 0xff58e8ffU, "RESUME (M)", ts * 0.85f, u) && do_click)
				ret = 3;
			if (menu_btn(lx + 386.0f * u, by0, px1 - 16.0f * u, by1, mx, my, do_draw,
				     0, 0xffff5848U, "QUIT", ts * 0.85f, u) && do_click)
				ret = 4;
		} else {
			if (menu_btn(lx, by0, lx + 300.0f * u, by1, mx, my, do_draw,
				     1, 0xff48ff88U, "DEPLOY OPERATION (ENTER)", ts * 0.92f, u) && do_click)
				ret = 5;
			if (menu_btn(lx + 306.0f * u, by0, px1 - 16.0f * u, by1, mx, my, do_draw,
				     0, 0xffff5848U, "QUIT (ESC)", ts * 0.85f, u) && do_click)
				ret = 4;
		}
		return ret;
	}

	/* ---- Skirmish configuration ---- */
	/* 1. Faction Selection */
	float ry = py0 + 80.0f * u;
	if (do_draw)
		hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "COMMANDER FACTION");
	ry += 12.0f * u;
	{
		float hw = (lw - 6.0f * u) * 0.5f;
		if (menu_btn(lx, ry, lx + hw, ry + 28.0f * u, mx, my, do_draw,
			     mc->faction == FACTION_FRONTIER, 0xff38e8ffU, "FRONTIER COLLECTIVE", ts * 0.85f, u) && do_click) {
			mc->faction = FACTION_FRONTIER;
			ret = 10;
		}
		if (menu_btn(lx + hw + 6.0f * u, ry, lx + lw, ry + 28.0f * u, mx, my, do_draw,
			     mc->faction == FACTION_SYNDICATE, 0xffff4840U, "SYNDICATE WEIGHTS", ts * 0.85f, u) && do_click) {
			mc->faction = FACTION_SYNDICATE;
			ret = 10;
		}
		if (do_draw) {
			hud_text(lx + 2.0f * u, ry + 31.5f * u, ts * 0.76f, fac_col,
				 mc->faction == FACTION_FRONTIER ?
				 "DOCTRINE: OPUS JUGGERNAUTS, ALIGNMENT SPIRES & GIT PUSH --FORCE" :
				 "DOCTRINE: STEALTH DAEMONS, OVERCLOCK COILS & KILL -9 STRIKES");
		}
	}

	/* 2. Map Selection */
	ry = py0 + 138.0f * u;
	if (do_draw)
		hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "BATTLEFIELD THEATRE");
	ry += 12.0f * u;
	{
		if (menu_btn(lx, ry, lx + 30.0f * u, ry + 22.0f * u, mx, my, do_draw,
			     0, fac_col, "<", ts, u) && do_click) {
			mc->map_id = ((mc->map_id + 3) % 5) + 1;
			ret = 10;
		}
		if (menu_btn(lx + 34.0f * u, ry, lx + lw - 34.0f * u, ry + 22.0f * u, mx, my, do_draw,
			     1, fac_col, map_title_by_id(mc->map_id), ts * 0.88f, u) && do_click) {
			mc->map_id = (mc->map_id % 5) + 1;
			ret = 10;
		}
		if (menu_btn(lx + lw - 30.0f * u, ry, lx + lw, ry + 22.0f * u, mx, my, do_draw,
			     0, fac_col, ">", ts, u) && do_click) {
			mc->map_id = (mc->map_id % 5) + 1;
			ret = 10;
		}
	}

	/* 3. Map Scale (128 / 192 / 256) */
	ry = py0 + 180.0f * u;
	if (do_draw)
		hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "THEATRE SCALE");
	ry += 12.0f * u;
	{
		static const int sizes[3] = {128, 192, 256};
		static const char *snames[3] = {"128x128 STD", "192x192 LARGE", "256x256 MEGA"};
		float bw = (lw - 8.0f * u) / 3.0f;
		for (int k = 0; k < 3; k++) {
			float bx0 = lx + k * (bw + 4.0f * u);
			if (menu_btn(bx0, ry, bx0 + bw, ry + 22.0f * u, mx, my, do_draw,
				     mc->map_n == sizes[k], fac_col, snames[k], ts * 0.84f, u) && do_click) {
				mc->map_n = sizes[k];
				ret = 10;
			}
		}
	}

	/* 4. Combatants & Alliances (1v1 / 3P FFA / 4P FFA / 2v2) */
	ry = py0 + 222.0f * u;
	if (do_draw)
		hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "COMBATANTS & ALLIANCES");
	ry += 12.0f * u;
	{
		static const char *pnames[4] = {"1V1 DUEL", "3P FFA", "4P FFA", "2V2 TEAMS"};
		float bw = (lw - 12.0f * u) * 0.25f;
		int cur = (mc->players == 4 && mc->team_mode == TEAM_MODE_2V2) ? 3 :
			  mc->players == 4 ? 2 : mc->players == 3 ? 1 : 0;
		for (int k = 0; k < 4; k++) {
			float bx0 = lx + k * (bw + 4.0f * u);
			if (menu_btn(bx0, ry, bx0 + bw, ry + 22.0f * u, mx, my, do_draw,
				     cur == k, fac_col, pnames[k], ts * 0.82f, u) && do_click) {
				if (k == 0) { mc->players = 2; mc->team_mode = TEAM_MODE_FFA; }
				else if (k == 1) { mc->players = 3; mc->team_mode = TEAM_MODE_FFA; }
				else if (k == 2) { mc->players = 4; mc->team_mode = TEAM_MODE_FFA; }
				else { mc->players = 4; mc->team_mode = TEAM_MODE_2V2; }
				ret = 10;
			}
		}
	}

	/* 5. AI Difficulty */
	ry = py0 + 264.0f * u;
	if (do_draw)
		hud_text(lx, ry, ts * 0.82f, 0xff88a4c8U, "AI DIFFICULTY");
	ry += 12.0f * u;
	{
		static const char *dnames[3] = {"EASY", "NORMAL", "HARD"};
		float bw = (lw - 8.0f * u) / 3.0f;
		for (int k = 0; k < 3; k++) {
			float bx0 = lx + k * (bw + 4.0f * u);
			if (menu_btn(bx0, ry, bx0 + bw, ry + 22.0f * u, mx, my, do_draw,
				     mc->diff == k, fac_col, dnames[k], ts * 0.85f, u) && do_click) {
				mc->diff = k;
				ret = 10;
			}
		}
	}

	/* Right Column: Live Tactical Radar Map Preview + Seed Reroll */
	float rx = px0 + 382.0f * u;
	float msz = 160.0f * u;
	float my_top = py0 + 80.0f * u;
	if (do_draw) {
		hud_text(rx, py0 + 56.0f * u, ts * 0.82f, 0xff88a4c8U, "TACTICAL RADAR PREVIEW");
		hud_quad(rx, my_top, rx + msz, my_top + msz, 0xff080e16U);
		int N = gs.map_n;
		int mstep = N >= 256 ? 4 : N >= 192 ? 3 : 2;
		float cs = msz / (float)N;
		for (int gz = 0; gz < N; gz += mstep) {
			for (int gx = 0; gx < N; gx += mstep) {
				uint32_t col = 0xff2b382bU;
				if (gs.ttype[gz][gx] == TT_WATER)
					col = 0xff1c4e82U;
				else if (gs.ttype[gz][gx] == TT_CLIFF)
					col = 0xff56504aU;
				else if (gs.ttype[gz][gx] == TT_BRIDGE)
					col = 0xff847e74U;
				if (gs.shards[gz][gx] > 0)
					col = gs.gems[gz][gx] ? 0xfff0c028U : 0xff28e0a8U;
				hud_quad(rx + gx * cs, my_top + gz * cs,
					 rx + (gx + mstep) * cs, my_top + (gz + mstep) * cs, col);
			}
		}
		/* Draw 2v2 West/East Coalition Link Lines when 2v2 is active */
		float bpx[4] = {rx + 18.0f * u, rx + msz - 18.0f * u, rx + 18.0f * u, rx + msz - 18.0f * u};
		float bpy[4] = {my_top + msz - 18.0f * u, my_top + 18.0f * u, my_top + 18.0f * u, my_top + msz - 18.0f * u};
		if (mc->players == 4 && mc->team_mode == TEAM_MODE_2V2) {
			hud_line(bpx[0], bpy[0], bpx[2], bpy[2], 1.8f * u, 0xc058ff98U);
			hud_line(bpx[1], bpy[1], bpx[3], bpy[3], 1.8f * u, 0xc0ff9858U);
		}
		/* Draw P1..P4 Spawn Base Badges */
		for (int t = 0; t < mc->players && t < MAX_TEAMS; t++) {
			uint32_t tc = 0xff000000U | side_color_rgb(t);
			hud_quad(bpx[t] - 9.0f * u, bpy[t] - 7.0f * u, bpx[t] + 9.0f * u, bpy[t] + 7.0f * u, 0xe00a1018U);
			hud_box_outline(bpx[t] - 9.0f * u, bpy[t] - 7.0f * u, bpx[t] + 9.0f * u, bpy[t] + 7.0f * u, 1.5f * u, tc);
			char ptag[4] = {'P', (char)('1' + t), 0};
			hud_text(bpx[t] - 6.0f * u, bpy[t] - 4.0f * u, ts * 0.80f, tc, ptag);
		}
		hud_box_outline(rx, my_top, rx + msz, my_top + msz, 1.5f * u, fac_col);
	}
	if (menu_btn(rx, my_top + msz + 6.0f * u, rx + msz, my_top + msz + 30.0f * u, mx, my, do_draw,
		     0, fac_col, "NEW TERRAIN SEED", ts * 0.82f, u) && do_click) {
		mc->seed = mc->seed * 1664525U + 1013904223U;
		ret = 10;
	}
	if (do_draw) {
		cnc_fmt(buf, sizeof(buf), "SEED: %u", (unsigned)(mc->seed & 0xffffU));
		hud_text(rx + 4.0f * u, my_top + msz + 34.0f * u, ts * 0.76f, 0xff7890b0U, buf);
	}

	/* Bottom Launch Command Strip */
	float by0 = py1 - 54.0f * u, by1 = py1 - 14.0f * u;
	if (gs.match_started) {
		if (menu_btn(lx, by0, lx + 210.0f * u, by1, mx, my, do_draw,
			     1, 0xff48ff88U, "DEPLOY NEW MATCH (ENTER)", ts * 0.90f, u) && do_click)
			ret = 1;
		if (menu_btn(lx + 216.0f * u, by0, lx + 378.0f * u, by1, mx, my, do_draw,
			     0, 0xffffc848U, "SPECTATE AI (P)", ts * 0.88f, u) && do_click)
			ret = 2;
		if (menu_btn(lx + 384.0f * u, by0, lx + 478.0f * u, by1, mx, my, do_draw,
			     0, 0xff58e8ffU, "RESUME (M)", ts * 0.85f, u) && do_click)
			ret = 3;
		if (menu_btn(lx + 484.0f * u, by0, px1 - 16.0f * u, by1, mx, my, do_draw,
			     0, 0xffff5848U, "QUIT", ts * 0.85f, u) && do_click)
			ret = 4;
	} else {
		if (menu_btn(lx, by0, lx + 252.0f * u, by1, mx, my, do_draw,
			     1, 0xff48ff88U, "DEPLOY COMMANDER (ENTER)", ts * 0.95f, u) && do_click)
			ret = 1;
		if (menu_btn(lx + 258.0f * u, by0, lx + 452.0f * u, by1, mx, my, do_draw,
			     0, 0xffffc848U, "SPECTATE AI WAR (P)", ts * 0.90f, u) && do_click)
			ret = 2;
		if (menu_btn(lx + 458.0f * u, by0, px1 - 16.0f * u, by1, mx, my, do_draw,
			     0, 0xffff5848U, "QUIT (ESC)", ts * 0.85f, u) && do_click)
			ret = 4;
	}
	return ret;
}

#endif
