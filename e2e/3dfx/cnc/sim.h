/*
 * Core RTS Simulation for Commit Wars (wshcnc):
 *   - 128x128, 192x192 & 256x256 Mega-Map tactical terrain (rivers, bridges, cliffs, Data Stream Vents,
 *     AI Token Shards & high-yield Golden Context Gems)
 *   - Up to 4 simultaneous players (Human + up to 3 AI, or 4 AI in Spectator; Free-For-All & 2v2 Teams)
 *   - Two asymmetric factions: The Frontier Collective vs The Open Weights Syndicate
 *   - LLM Infrastructure tech tree, Compute/Power grid, Token storage & rolling credit counter
 *   - Autonomous Scraper Rig harvester state machine, Merge Engineer capture, Stealth & CI regen
 *   - Grid A* / waypoint pathfinding, turret tracking, projectiles, laser/arc beams & particles
 *   - Multi-difficulty Skirmish AI (base building, harvester defense, combined-arms waves & supers)
 *   - Operations Campaign (2x4 scripted missions with briefings & alternate objectives)
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_SIM_H
#define WSH_CNC_SIM_H

#define MAX_MAP_N 256
#define MAX_TEAMS 4
#define CELL 9.0f
#define HARV_CAP 700
#define SUPER_CHARGE_TIME 75.0f

#define MAX_BLDGS 320
#define MAX_UNITS 512
#define MAX_PROJS 224
#define MAX_BEAMS 64
#define MAX_PARTS 320
#define MAX_VENTS 36

enum { FACTION_FRONTIER = 0, FACTION_SYNDICATE = 1 };
enum { TEAM_MODE_FFA = 0, TEAM_MODE_2V2 = 1 };
enum { FOW_UNSEEN = 0, FOW_SHROUD = 1, FOW_VISIBLE = 2 };
enum { TT_GROUND = 0, TT_CLIFF = 1, TT_WATER = 2, TT_BRIDGE = 3, TT_ROAD = 4 };
enum { MODE_NORMAL = 0, MODE_PLACE = 1, MODE_REPAIR = 2, MODE_SELL = 3, MODE_SUPER = 4, MODE_AMOVE = 5 };

enum btype {
	BT_NONE = 0,
	BT_HUB = 1,
	BT_RACK = 2,
	BT_REFINERY = 3,
	BT_SILO = 4,
	BT_CLI = 5,
	BT_FOUNDRY = 6,
	BT_RADAR = 7,
	BT_LAB = 8,
	BT_TURRET = 9,
	BT_SPIRE = 10,
	BT_COIL = 11,
	BT_WALL = 12,
	BT_SAM = 13,
	BT_GATE = 14,
	BT_COUNT = 15,
};

enum utype {
	UT_BOT = 0,
	UT_SAPPER = 1,
	UT_ENGINEER = 2,
	UT_HARVESTER = 3,
	UT_BUGGY = 4,
	UT_TANK = 5,
	UT_ARTY = 6,
	UT_JUGGERNAUT = 7,
	UT_STEALTH = 8,
	UT_INIT_RIG = 9,
	UT_ORBITER = 10,
	UT_COUNT = 11,
};

enum {
	ALERT_UNDER_ATK = 0,
	ALERT_UNIT_LOST = 1,
	ALERT_BLDG_LOST = 2,
	ALERT_LOW_POWER = 3,
	ALERT_HARV_ATK = 4,
	ALERT_BASE_ATK = 5,
	ALERT_COUNT = 6,
};

struct bldg_def {
	const char *short_name, *name;
	int size, cost, hp, power, storage, mesh;
	float sight, range, rof;
	int dmg;
	uint8_t anti_air; /* 1 = prefers / specializes vs flying units */
};

static const struct bldg_def binfo[BT_COUNT] = {
	{"NONE", "NONE", 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0},
	{"MAIN HUB", "MAIN BRANCH HUB", 3, 1500, 1600, 30, 1000, MESH_HUB, 10.0f, 0, 0, 0, 0},
	{"GPU RACK", "GPU COMPUTE RACK", 2, 300, 650, 100, 0, MESH_RACK, 6.5f, 0, 0, 0, 0},
	{"REFINERY", "TOKEN REFINERY", 3, 1000, 1100, -30, 2000, MESH_REFINERY, 8.0f, 0, 0, 0, 0},
	{"SILO", "CONTEXT SILO", 1, 150, 380, -5, 1500, MESH_SILO, 5.0f, 0, 0, 0, 0},
	{"PROMPT CLI", "PROMPT CLI", 2, 400, 800, -20, 0, MESH_CLI, 7.5f, 0, 0, 0, 0},
	{"FOUNDRY", "AGENT FOUNDRY", 3, 1100, 1300, -40, 0, MESH_FOUNDRY, 8.5f, 0, 0, 0, 0},
	{"RADAR", "OBSERVABILITY ARRAY", 2, 700, 750, -40, 0, MESH_RADAR_BASE, 13.0f, 0, 0, 0, 0},
	{"WEIGHT LAB", "WEIGHT LAB", 2, 1300, 950, -60, 0, MESH_LAB, 9.0f, 0, 0, 0, 0},
	{"GUARDRAIL", "GUARDRAIL TURRET", 1, 450, 620, -15, 0, MESH_TURRET_BASE, 8.5f, 52.0f, 0.75f, 28, 0},
	{"SPIRE", "ALIGNMENT SPIRE", 1, 1100, 780, -60, 0, MESH_SPIRE, 10.0f, 74.0f, 2.50f, 165, 0},
	{"OVERCLOCK", "OVERCLOCK COIL", 1, 950, 720, -55, 0, MESH_COIL, 9.5f, 64.0f, 2.05f, 125, 0},
	{"AIRGAP", "AIRGAP WALL", 1, 75, 420, 0, 0, MESH_WALL, 3.5f, 0, 0, 0, 0},
	{"SAM SITE", "PACKET FILTER SAM", 1, 650, 580, -25, 0, MESH_SAM, 10.0f, 78.0f, 0.55f, 42, 1},
	{"FW GATE", "FIREWALL GATE", 1, 120, 380, 0, 0, MESH_GATE, 3.5f, 0, 0, 0, 0},
};

struct unit_def {
	const char *short_name, *name, *role;
	int cost, hp, from_foundry, mesh, turret_mesh;
	float speed, rad, sight, range, rof;
	int dmg, splash;
	uint8_t air; /* 1 = flying (ignores ground pathing / buildings / crush) */
};

static const struct unit_def uinfo[UT_COUNT] = {
	{"AUTOBOT", "AUTOCOMPLETE BOT", "FAST PULSE SCOUT", 120, 110, 0, MESH_BOT, 0, 18.5f, 1.4f, 7.5f, 34.0f, 0.55f, 14, 0, 0},
	{"SAPPER", "REGEX SAPPER", "ANTI-ARMOR ROCKET", 260, 145, 0, MESH_SAPPER, 0, 14.5f, 1.5f, 8.0f, 46.0f, 1.25f, 38, 1, 0},
	{"ENGINEER", "MERGE ENGINEER", "CAPTURES / REPAIRS", 450, 105, 0, MESH_ENGINEER, 0, 15.0f, 1.4f, 6.5f, 0.0f, 0.0f, 0, 0, 0},
	{"SCRAPER", "SCRAPER RIG", "MINES AI TOKENS", 900, 680, 1, MESH_HARVESTER, 0, 14.0f, 2.9f, 7.5f, 0.0f, 0.0f, 0, 0, 0},
	{"BUGGY", "HOTFIX BUGGY", "RAPID RAIDER", 420, 240, 1, MESH_BUGGY, MESH_BUGGY_GUN, 26.5f, 2.1f, 9.5f, 40.0f, 0.42f, 16, 0, 0},
	{"REFACTOR", "REFACTOR TANK", "MAIN BATTLE TANK", 750, 480, 1, MESH_TANK, MESH_TANK_TURRET, 17.5f, 2.6f, 8.5f, 52.0f, 1.35f, 52, 1, 0},
	{"INJECTOR", "PROMPT INJECTOR", "LONG-RANGE SIEGE", 850, 260, 1, MESH_ARTY, 0, 13.0f, 2.5f, 9.5f, 84.0f, 2.55f, 82, 2, 0},
	{"JUGGERNAUT", "OPUS JUGGERNAUT", "HEAVY + SELF-HEAL", 1500, 860, 1, MESH_JUGGERNAUT, MESH_JUGGERNAUT_TURRET, 12.5f, 3.2f, 9.5f, 60.0f, 1.45f, 96, 2, 0},
	{"RAIDER", "QUANTIZED RAIDER", "CLOAKED AMBUSH", 950, 340, 1, MESH_STEALTH, 0, 22.5f, 2.4f, 9.5f, 50.0f, 1.55f, 78, 1, 0},
	{"INIT RIG", "INIT RIG", "DEPLOYS MAIN HUB", 1600, 750, 1, MESH_INIT_RIG, 0, 12.0f, 3.1f, 8.5f, 0.0f, 0.0f, 0, 0, 0},
	{"ORBITER", "INFERENCE ORBITER", "AIR SCOUT / RAIDER", 800, 220, 1, MESH_ORBITER, 0, 28.0f, 2.2f, 12.0f, 46.0f, 0.48f, 26, 0, 1},
};

struct bldg {
	uint8_t active, team, type, selected, repairing;
	int gx, gz, hp, max_hp;
	float x, y, z, turret_yaw, cd, flash, build_anim;
	float rally_x, rally_z;
};

enum {
	UORDER_IDLE = 0,
	UORDER_MOVE = 1,
	UORDER_AMOVE = 2,
	UORDER_ATTACK_U = 3,
	UORDER_ATTACK_B = 4,
	UORDER_HARVEST = 5,
	UORDER_RETURN = 6,
	UORDER_ENTER_B = 7,
};

struct unit {
	uint8_t active, team, type, selected, group, cloaked, rank;
	uint8_t order;
	uint16_t xp;
	int target_id;
	int hp, max_hp;
	int cargo, gem_cargo;
	float x, y, z, yaw, turret_yaw;
	float goal_x, goal_z, wp_x, wp_z, repath_t;
	float cd, flash, reveal_t, harv_t;
	int harv_gx, harv_gz;
};

struct proj {
	uint8_t active, team, splash;
	int16_t src_uid;
	int dmg;
	float x, y, z, tx, ty, tz, spd, arc, prog, dist;
	uint32_t col;
};

struct beam {
	uint8_t active, zap;
	float x0, y0, z0, x1, y1, z1, life, max_life;
	uint32_t col;
};

struct part {
	uint8_t active, additive;
	float x, y, z, vx, vy, vz, rad, life, max_life;
	uint32_t col;
};

struct side {
	int active, eliminated, faction;
	float tokens;
	int disp_tokens, max_tokens;
	int power_out, power_use, low_power;
	uint8_t has_hub, has_rack, has_ref, has_cli, has_foundry, has_radar, has_lab;
	/* Building production queue */
	int b_queue, b_ready, b_paused;
	float b_prog;
	/* Unit production queue */
	int u_active;
	int u_qcount[UT_COUNT];
	float u_prog;
	/* Superweapon */
	float super_prog;
	int super_ready;
	/* AI brain timers */
	float ai_think_t, ai_wave_t, ai_scout_t;
	int ai_difficulty; /* 0=easy, 1=normal, 2=hard */
};

static struct {
	int map_id, map_n, num_teams, team_mode;
	int victory, winner_team, player_ai, spec_team, auto_cam, classic_mouse;
	uint32_t seed;
	float time;
	/* Operations Campaign runtime (0 camp_active = skirmish) */
	int camp_active, camp_side, camp_mission, camp_obj, camp_obj_arg, camp_obj_count;
	float camp_survive_left;
	uint32_t camp_bmask, camp_umask;
	int briefing_open;
	char brief_title[48], brief_l1[72], brief_l2[72], brief_l3[72];
	float alert_cd[ALERT_COUNT];
	uint8_t was_low_power;
	uint8_t ttype[MAX_MAP_N][MAX_MAP_N];
	float hgt[MAX_MAP_N + 1][MAX_MAP_N + 1];
	uint16_t shards[MAX_MAP_N][MAX_MAP_N];
	uint8_t gems[MAX_MAP_N][MAX_MAP_N];
	uint8_t fow[MAX_MAP_N][MAX_MAP_N]; /* 2 bits per team (0..3) packed in 1 byte! */
	int16_t bldg_occ[MAX_MAP_N][MAX_MAP_N]; /* -1 or bldg index */
	int vent_gx[MAX_VENTS], vent_gz[MAX_VENTS], n_vents;
	float vent_t;

	struct side sides[MAX_TEAMS];
	struct bldg bldgs[MAX_BLDGS];
	struct unit units[MAX_UNITS];
	struct proj projs[MAX_PROJS];
	struct beam beams[MAX_BEAMS];
	struct part parts[MAX_PARTS];

	int mx, my, hover_gx, hover_gz;
	int hover_uid, hover_bid; /* battlefield hover under cursor (-1 = none) */
	int cursor_mode, menu_open, match_started;
	int drag_active, drag_x0, drag_y0;
	float alert_x, alert_z, alert_ping_t;
	char toast[64];
	float toast_t;
} gs;

static int are_allies(int t1, int t2)
{
	if (t1 == t2)
		return 1;
	if (gs.team_mode == TEAM_MODE_2V2 && gs.num_teams == 4) {
		/* 2v2 Coalitions: West (0=SW & 2=NW) vs East (1=NE & 3=SE) */
		return (t1 & 1) == (t2 & 1);
	}
	return 0;
}

static int are_enemies(int t1, int t2)
{
	return !are_allies(t1, t2);
}

/* Distinct RTS team colors: P1 matches chosen faction; P2..P4 use distinct high-contrast colors */
static uint32_t side_color_rgb(int team)
{
	int t0_fr = (gs.sides[0].faction == FACTION_FRONTIER);
	if (team <= 0)
		return t0_fr ? 0x38b8ffU : 0xe8382cU;
	if (team == 1)
		return t0_fr ? 0xe8382cU : 0x38b8ffU;
	if (team == 2)
		return 0xf0b828U; /* Amber / Gold (NW) */
	return 0x34d868U;         /* Emerald Green (SE) */
}

static const char *side_corner_tag(int team)
{
	return team == 0 ? "SW" : team == 1 ? "NE" : team == 2 ? "NW" : "SE";
}

static const char *map_title_of(int map_id)
{
	switch (map_id) {
	case 1: return "SILICON CROSSING";
	case 2: return "DARK FIBER CANYON";
	case 3: return "MERGE CRATER";
	case 4: return "QUADRANT NEXUS";
	default: return "TWIN FORKS BASIN";
	}
}

static uint8_t fow_team_get(int team, int gx, int gz)
{
	return (uint8_t)((gs.fow[gz][gx] >> ((team & 3) * 2)) & 3U);
}

static void fow_team_set(int team, int gx, int gz, uint8_t v)
{
	int sh = (team & 3) * 2;
	gs.fow[gz][gx] = (uint8_t)((gs.fow[gz][gx] & ~(3U << sh)) | ((v & 3U) << sh));
}

/* Effective visibility for pteam (merges allied vision automatically in 2v2!) */
static uint8_t fow_view_at(int pteam, int gx, int gz)
{
	if (gx < 0) gx = 0;
	if (gx >= gs.map_n) gx = gs.map_n - 1;
	if (gz < 0) gz = 0;
	if (gz >= gs.map_n) gz = gs.map_n - 1;
	uint8_t best = fow_team_get(pteam, gx, gz);
	if (gs.team_mode == TEAM_MODE_2V2 && gs.num_teams == 4) {
		uint8_t a = fow_team_get(pteam ^ 2, gx, gz);
		if (a > best)
			best = a;
	}
	return best;
}

static void set_toast(const char *msg)
{
	int i = 0;
	while (msg[i] && i < 63) {
		gs.toast[i] = msg[i];
		i++;
	}
	gs.toast[i] = 0;
	gs.toast_t = 3.2f;
}

/* Sound and toast alerts for the human player (cooldown so spam doesn't drown the UI) */
static void player_alert(int kind, const char *msg, float wx, float wz)
{
	if (gs.player_ai || kind < 0 || kind >= ALERT_COUNT)
		return;
	if (gs.alert_cd[kind] > 0.0f)
		return;
	gs.alert_cd[kind] = (kind == ALERT_LOW_POWER) ? 14.0f : (kind == ALERT_UNIT_LOST) ? 3.2f : 5.0f;
	set_toast(msg);
	cnc_sfx(SFX_BUILD_READY);
	if (wx >= 0.0f && wz >= 0.0f) {
		gs.alert_x = wx;
		gs.alert_z = wz;
		gs.alert_ping_t = 3.4f;
	}
}

static int unit_is_air(int ut)
{
	return ut >= 0 && ut < UT_COUNT && uinfo[ut].air;
}

static float tile_h(int gx, int gz)
{
	int n = gs.map_n > 0 ? gs.map_n : 128;
	if (gx < 0) gx = 0;
	if (gx >= n) gx = n - 1;
	if (gz < 0) gz = 0;
	if (gz >= n) gz = n - 1;
	return 0.25f * (gs.hgt[gz][gx] + gs.hgt[gz][gx + 1] + gs.hgt[gz + 1][gx] + gs.hgt[gz + 1][gx + 1]);
}

static float terrain_y(float wx, float wz)
{
	int gx = (int)(wx / CELL), gz = (int)(wz / CELL);
	return tile_h(gx, gz);
}

static void spawn_part(float x, float y, float z, float vx, float vy, float vz,
		       float rad, float life, uint32_t col, uint8_t additive)
{
	for (int i = 0; i < MAX_PARTS; i++) {
		if (!gs.parts[i].active) {
			gs.parts[i] = (struct part){1, additive, x, y, z, vx, vy, vz, rad, life, life, col};
			return;
		}
	}
}

static void spawn_explosion(float x, float y, float z, float scale, int big)
{
	int cnt = big ? 14 : 6;
	for (int i = 0; i < cnt; i++) {
		float a = rndf() * TAU, sp = (4.0f + rndf() * 14.0f) * scale;
		uint32_t col = (i & 1) ? 0xff8824U : 0xffdf68U;
		spawn_part(x, y + 0.8f, z, cosf(a) * sp, (5.0f + rndf() * 12.0f) * scale, sinf(a) * sp,
			   (1.8f + rndf() * 2.2f) * scale, 0.35f + rndf() * 0.35f, col, 1);
	}
	for (int i = 0; i < (big ? 8 : 3); i++) {
		float a = rndf() * TAU, sp = (2.0f + rndf() * 6.0f) * scale;
		spawn_part(x, y + 1.2f, z, cosf(a) * sp, 6.0f + rndf() * 7.0f, sinf(a) * sp,
			   (2.2f + rndf() * 2.0f) * scale, 0.7f + rndf() * 0.5f, 0x383c44U, 0);
	}
}

static void spawn_beam(float x0, float y0, float z0, float x1, float y1, float z1,
		       float life, uint32_t col, uint8_t zap)
{
	for (int i = 0; i < MAX_BEAMS; i++) {
		if (!gs.beams[i].active) {
			gs.beams[i] = (struct beam){1, zap, x0, y0, z0, x1, y1, z1, life, life, col};
			return;
		}
	}
}

static void refresh_side_tech(int team)
{
	struct side *s = &gs.sides[team];
	s->has_hub = s->has_rack = s->has_ref = s->has_cli = s->has_foundry = s->has_radar = s->has_lab = 0;
	s->power_out = 0;
	s->power_use = 0;
	s->max_tokens = 1500;
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active || b->team != team)
			continue;
		if (b->type == BT_HUB) s->has_hub = 1;
		if (b->type == BT_RACK) s->has_rack = 1;
		if (b->type == BT_REFINERY) s->has_ref = 1;
		if (b->type == BT_CLI) s->has_cli = 1;
		if (b->type == BT_FOUNDRY) s->has_foundry = 1;
		if (b->type == BT_RADAR) s->has_radar = 1;
		if (b->type == BT_LAB) s->has_lab = 1;
		int pw = binfo[b->type].power;
		if (pw >= 0)
			s->power_out += pw;
		else
			s->power_use += -pw;
		s->max_tokens += binfo[b->type].storage;
	}
	s->low_power = (s->power_use > s->power_out);
}

static int can_build_bldg(int team, int bt)
{
	const struct side *s = &gs.sides[team];
	if (!s->has_hub)
		return 0;
	if (team == 0 && gs.camp_active && gs.camp_bmask && !(gs.camp_bmask & (1u << bt)))
		return 0;
	switch (bt) {
	case BT_RACK: return 1;
	case BT_REFINERY: return s->has_rack;
	case BT_SILO: return s->has_ref;
	case BT_CLI: return s->has_rack;
	case BT_WALL:
	case BT_GATE: return 1;
	case BT_TURRET: return s->has_cli;
	case BT_FOUNDRY: return s->has_ref;
	case BT_RADAR: return s->has_ref;
	case BT_SPIRE: return s->faction == FACTION_FRONTIER && s->has_radar;
	case BT_COIL: return s->faction == FACTION_SYNDICATE && s->has_radar;
	case BT_SAM: return s->has_radar;
	case BT_LAB: return s->has_foundry && s->has_radar;
	default: return 0;
	}
}

static int can_build_unit(int team, int ut)
{
	const struct side *s = &gs.sides[team];
	if (team == 0 && gs.camp_active && gs.camp_umask && !(gs.camp_umask & (1u << ut)))
		return 0;
	switch (ut) {
	case UT_BOT:
	case UT_SAPPER:
	case UT_ENGINEER:
		return s->has_cli;
	case UT_HARVESTER:
	case UT_BUGGY:
	case UT_TANK:
		return s->has_foundry;
	case UT_ARTY:
	case UT_ORBITER:
		return s->has_foundry && s->has_radar;
	case UT_JUGGERNAUT:
		return s->faction == FACTION_FRONTIER && s->has_foundry && s->has_lab;
	case UT_STEALTH:
		return s->faction == FACTION_SYNDICATE && s->has_foundry && s->has_lab;
	case UT_INIT_RIG:
		return s->has_foundry && s->has_lab;
	default:
		return 0;
	}
}

/* Strict passability (no buildings). Used for placement / exit clearance. */
static int tile_passable(int gx, int gz)
{
	if (gx < 1 || gx >= gs.map_n - 1 || gz < 1 || gz >= gs.map_n - 1)
		return 0;
	uint8_t t = gs.ttype[gz][gx];
	if (t == TT_WATER || t == TT_CLIFF)
		return 0;
	if (gs.bldg_occ[gz][gx] >= 0)
		return 0;
	return 1;
}

/* Team-aware passability: friendly Firewall Gates are open, walls & enemy gates block. */
static int tile_passable_for(int team, int gx, int gz)
{
	if (gx < 1 || gx >= gs.map_n - 1 || gz < 1 || gz >= gs.map_n - 1)
		return 0;
	uint8_t t = gs.ttype[gz][gx];
	if (t == TT_WATER || t == TT_CLIFF)
		return 0;
	int bid = gs.bldg_occ[gz][gx];
	if (bid < 0)
		return 1;
	const struct bldg *b = &gs.bldgs[bid];
	if (b->active && b->type == BT_GATE && are_allies(team, b->team))
		return 1;
	return 0;
}

static int bldg_is_fort(int bt)
{
	return bt == BT_WALL || bt == BT_GATE;
}

static int tile_buildable(int team, int gx, int gz)
{
	(void)team;
	if (gx < 2 || gx >= gs.map_n - 2 || gz < 2 || gz >= gs.map_n - 2)
		return 0;
	uint8_t t = gs.ttype[gz][gx];
	if (t != TT_GROUND && t != TT_ROAD)
		return 0;
	if (gs.bldg_occ[gz][gx] >= 0 || gs.shards[gz][gx] > 0)
		return 0;
	/* Check no unit standing right on tile */
	for (int i = 0; i < MAX_UNITS; i++) {
		if (!gs.units[i].active)
			continue;
		int ux = (int)(gs.units[i].x / CELL), uz = (int)(gs.units[i].z / CELL);
		if (ux == gx && uz == gz)
			return 0;
	}
	return 1;
}

static int near_friendly_bldg(int team, int gx, int gz, int sz)
{
	float cx = gx + sz * 0.5f, cz = gz + sz * 0.5f;
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active || b->team != team)
			continue;
		float bx = b->gx + binfo[b->type].size * 0.5f;
		float bz = b->gz + binfo[b->type].size * 0.5f;
		float dx = cx - bx, dz = cz - bz;
		if (dx * dx + dz * dz <= 11.5f * 11.5f)
			return 1;
	}
	return 0;
}

static int can_place_at(int team, int bt, int gx, int gz)
{
	int sz = binfo[bt].size;
	if (bt != BT_HUB && !near_friendly_bldg(team, gx, gz, sz))
		return 0;
	for (int dz = 0; dz < sz; dz++)
		for (int dx = 0; dx < sz; dx++)
			if (!tile_buildable(team, gx + dx, gz + dz))
				return 0;
	/* Keep south exit row clear for Refinery / CLI / Foundry */
	if (bt == BT_REFINERY || bt == BT_CLI || bt == BT_FOUNDRY) {
		int ez = gz + sz;
		if (ez >= gs.map_n - 1 || !tile_passable(gx + sz / 2, ez))
			return 0;
	}
	return 1;
}

static int spawn_unit(int team, int ut, float wx, float wz)
{
	for (int i = 0; i < MAX_UNITS; i++) {
		if (!gs.units[i].active) {
			struct unit *un = &gs.units[i];
			memset(un, 0, sizeof(*un));
			un->active = 1;
			un->team = (uint8_t)team;
			un->type = (uint8_t)ut;
			un->max_hp = uinfo[ut].hp;
			un->hp = un->max_hp;
			/* Nudge out if overlapping another unit */
			for (int k = 0; k < 12; k++) {
				int hit = 0;
				for (int j = 0; j < MAX_UNITS; j++) {
					if (j != i && gs.units[j].active) {
						float dx = gs.units[j].x - wx, dz = gs.units[j].z - wz;
						if (dx * dx + dz * dz < 14.0f) {
							hit = 1;
							break;
						}
					}
				}
				int gx = (int)(wx / CELL), gz = (int)(wz / CELL);
				if (!hit && tile_passable(gx, gz))
					break;
				float ang = k * 1.1f;
				wx += cosf(ang) * 5.0f;
				wz += sinf(ang) * 5.0f;
			}
			un->x = wx, un->z = wz;
			un->y = terrain_y(wx, wz);
			un->goal_x = wx, un->goal_z = wz;
			un->wp_x = wx, un->wp_z = wz;
			un->harv_gx = -1, un->harv_gz = -1;
			if (ut == UT_HARVESTER)
				un->order = UORDER_HARVEST;
			return i;
		}
	}
	return -1;
}

static int place_building(int team, int bt, int gx, int gz, int free_harv)
{
	for (int i = 0; i < MAX_BLDGS; i++) {
		if (!gs.bldgs[i].active) {
			struct bldg *b = &gs.bldgs[i];
			memset(b, 0, sizeof(*b));
			b->active = 1;
			b->team = (uint8_t)team;
			b->type = (uint8_t)bt;
			b->gx = gx, b->gz = gz;
			int sz = binfo[bt].size;
			int mhp = binfo[bt].hp;
			if (gs.sides[team].faction == FACTION_FRONTIER)
				mhp = mhp * 11 / 10; /* Frontier +10% structural armor */
			b->max_hp = mhp;
			b->hp = mhp;
			b->x = (gx + sz * 0.5f) * CELL;
			b->z = (gz + sz * 0.5f) * CELL;
			b->y = tile_h(gx + sz / 2, gz + sz / 2);
			b->build_anim = (gs.time > 0.25f) ? 0.05f : 1.0f;
			b->rally_x = b->x;
			b->rally_z = (gz + sz + 1.5f) * CELL;
			for (int dz = 0; dz < sz; dz++)
				for (int dx = 0; dx < sz; dx++)
					gs.bldg_occ[gz + dz][gx + dx] = (int16_t)i;
			refresh_side_tech(team);
			if (bt == BT_REFINERY && free_harv)
				spawn_unit(team, UT_HARVESTER, b->x, (gz + sz + 0.8f) * CELL);
			return i;
		}
	}
	return -1;
}

static void destroy_building(int idx)
{
	struct bldg *b = &gs.bldgs[idx];
	if (!b->active)
		return;
	int sz = binfo[b->type].size;
	for (int dz = 0; dz < sz; dz++)
		for (int dx = 0; dx < sz; dx++)
			if (gs.bldg_occ[b->gz + dz][b->gx + dx] == idx)
				gs.bldg_occ[b->gz + dz][b->gx + dx] = -1;
	spawn_explosion(b->x, b->y + 2.0f, b->z, 1.5f, 1);
	cnc_sfx(SFX_EXPLODE);
	int t = b->team;
	float bx = b->x, bz = b->z;
	int btype = b->type;
	b->active = 0;
	refresh_side_tech(t);
	if (t == 0 && !gs.player_ai) {
		char msg[64];
		cnc_fmt(msg, sizeof(msg), "%s DESTROYED!", binfo[btype].short_name);
		player_alert(ALERT_BLDG_LOST, msg, bx, bz);
	}
}

/* Sow an AI Token Shard field around (cx, cz) */
static void sow_shard_patch(int cx, int cz, int rad, int is_gem)
{
	int N = gs.map_n;
	if (gs.n_vents < MAX_VENTS) {
		gs.vent_gx[gs.n_vents] = cx;
		gs.vent_gz[gs.n_vents] = cz;
		gs.n_vents++;
	}
	for (int dz = -rad; dz <= rad; dz++) {
		for (int dx = -rad; dx <= rad; dx++) {
			int d2 = dx * dx + dz * dz;
			if (d2 > rad * rad)
				continue;
			int gx = cx + dx, gz = cz + dz;
			if (gx < 2 || gx >= N - 2 || gz < 2 || gz >= N - 2)
				continue;
			if (gs.ttype[gz][gx] != TT_GROUND)
				continue;
			gs.shards[gz][gx] = (uint16_t)(is_gem ? (650 - d2 * 22) : (420 - d2 * 16));
			if ((int16_t)gs.shards[gz][gx] < 140)
				gs.shards[gz][gx] = 140;
			gs.gems[gz][gx] = (uint8_t)is_gem;
		}
	}
}

static void generate_map(int map_id, uint32_t seed)
{
	int N = gs.map_n;
	#define SC(v) (((v) * N) / 128)
	rng_s = seed ^ ((uint32_t)map_id * 0x85ebca6bU) ^ ((uint32_t)N * 0x27d4eb2dU);
	if (!rng_s)
		rng_s = 1;
	gs.n_vents = 0;
	for (int z = 0; z <= N; z++) {
		for (int x = 0; x <= N; x++) {
			float n = vnoise(x * 0.11f, z * 0.11f, 16, seed & 0xffff);
			gs.hgt[z][x] = (n - 0.5f) * 1.45f;
		}
	}
	for (int z = 0; z < N; z++) {
		for (int x = 0; x < N; x++) {
			gs.ttype[z][x] = TT_GROUND;
			gs.shards[z][x] = 0;
			gs.gems[z][x] = 0;
			gs.fow[z][x] = 0;
			gs.bldg_occ[z][x] = -1;
		}
	}

	/* Flatten all 4 corner starting plateaus (SW, NE, NW, SE) + central Golden Gem arena! */
	for (int z = N - 40; z <= N - 5; z++)
		for (int x = 5; x <= 40; x++)
			gs.hgt[z][x] = 0.0f;
	for (int z = 5; z <= 40; z++)
		for (int x = N - 40; x <= N - 5; x++)
			gs.hgt[z][x] = 0.0f;
	for (int z = 5; z <= 40; z++)
		for (int x = 5; x <= 40; x++)
			gs.hgt[z][x] = 0.0f;
	for (int z = N - 40; z <= N - 5; z++)
		for (int x = N - 40; x <= N - 5; x++)
			gs.hgt[z][x] = 0.0f;
	for (int z = N / 2 - SC(14); z <= N / 2 + SC(14); z++)
		for (int x = N / 2 - SC(14); x <= N / 2 + SC(14); x++)
			gs.hgt[z][x] = 0.0f;

	if (map_id == 1) {
		/* Map 1: SILICON CROSSING — diagonal river in 1v1; gentle W-to-E river in 3P/4P so NW/SE bases stay dry! */
		for (int z = 0; z < N; z++) {
			for (int x = 0; x < N; x++) {
				if (gs.num_teams <= 2) {
					int diag = x - z;
					if (abs(diag) <= 3) {
						int sum = x + z;
						int br1 = abs(sum - N) <= SC(8);
						int br2 = abs(sum - SC(52)) <= SC(6);
						int br3 = abs(sum - SC(92)) <= SC(5);
						int br4 = abs(sum - (2 * N - SC(52))) <= SC(6);
						if (br1 || br2 || br3 || br4) {
							gs.ttype[z][x] = TT_BRIDGE;
							gs.hgt[z][x] = 0.2f;
						} else {
							gs.ttype[z][x] = TT_WATER;
							gs.hgt[z][x] = -1.6f;
						}
					}
				} else {
					int rz = N / 2 + (x - N / 2) / 5;
					if (abs(z - rz) <= 3) {
						int br1 = abs(x - N / 2) <= SC(7);
						int br2 = abs(x - SC(24)) <= SC(5);
						int br3 = abs(x - (N - SC(24))) <= SC(5);
						int br4 = abs(x - SC(44)) <= SC(4) || abs(x - (N - SC(44))) <= SC(4);
						if (br1 || br2 || br3 || br4) {
							gs.ttype[z][x] = TT_BRIDGE;
							gs.hgt[z][x] = 0.2f;
						} else {
							gs.ttype[z][x] = TT_WATER;
							gs.hgt[z][x] = -1.6f;
						}
					}
				}
			}
		}
	} else if (map_id == 2) {
		/* Map 2: DARK FIBER CANYON — rocky mesa ridges forming tactical corridors */
		for (int z = SC(28); z <= N - SC(29); z++) {
			for (int x = SC(28); x <= N - SC(29); x++) {
				int m1 = (abs(x - SC(46)) <= 3 && ((z >= SC(34) && z <= SC(55)) || (z >= SC(68) && z <= SC(84))));
				int m2 = (abs(x - SC(81)) <= 3 && ((z >= SC(43) && z <= SC(59)) || (z >= SC(72) && z <= SC(93))));
				int m3 = (abs(z - SC(42)) <= 2 && x >= SC(56) && x <= SC(70));
				int m4 = (abs(z - SC(85)) <= 2 && x >= SC(57) && x <= SC(71));
				if (m1 || m2 || m3 || m4) {
					gs.ttype[z][x] = TT_CLIFF;
					gs.hgt[z][x] = 5.6f;
				}
			}
		}
	} else if (map_id == 3) {
		/* Map 3: MERGE CRATER — central Golden Gem crater flanked by 4 coolant lakes */
		int r_big = SC(6) * SC(6), r_sm = SC(5) * SC(5);
		for (int z = 0; z < N; z++) {
			for (int x = 0; x < N; x++) {
				int d1 = (x - SC(42)) * (x - SC(42)) + (z - SC(42)) * (z - SC(42));
				int d2 = (x - (N - SC(42))) * (x - (N - SC(42))) + (z - (N - SC(42))) * (z - (N - SC(42)));
				int d3 = (x - SC(42)) * (x - SC(42)) + (z - (N - SC(42))) * (z - (N - SC(42)));
				int d4 = (x - (N - SC(42))) * (x - (N - SC(42))) + (z - SC(42)) * (z - SC(42));
				if (d1 <= r_big || d2 <= r_big || d3 <= r_sm || d4 <= r_sm) {
					gs.ttype[z][x] = TT_WATER;
					gs.hgt[z][x] = -1.5f;
				}
			}
		}
	} else if (map_id == 4) {
		/* Map 4: QUADRANT NEXUS — 4-way cross coolant rivers + central Golden Gem citadel island + 8 bridges! */
		int mid = N / 2, isl = SC(14);
		for (int z = 0; z < N; z++) {
			for (int x = 0; x < N; x++) {
				int dx = abs(x - mid), dz = abs(z - mid);
				int on_ring = ((dx >= isl && dx <= isl + 3 && dz <= isl + 3) ||
					       (dz >= isl && dz <= isl + 3 && dx <= isl + 3));
				int on_arm = ((dx <= 2 && dz > isl + 3) || (dz <= 2 && dx > isl + 3));
				if (on_ring || on_arm) {
					int br_isl = (dx <= 4 && dz >= isl && dz <= isl + 3) ||
						     (dz <= 4 && dx >= isl && dx <= isl + 3);
					int br_out = (dx <= 2 && (abs(z - SC(26)) <= 4 || abs(z - (N - SC(26))) <= 4)) ||
						     (dz <= 2 && (abs(x - SC(26)) <= 4 || abs(x - (N - SC(26))) <= 4));
					if (br_isl || br_out) {
						gs.ttype[z][x] = TT_BRIDGE;
						gs.hgt[z][x] = 0.2f;
					} else {
						gs.ttype[z][x] = TT_WATER;
						gs.hgt[z][x] = -1.6f;
					}
				}
			}
		}
	} else {
		/* Map 5: TWIN FORKS BASIN — twin N-S rivers + cliff bastions + rich central Golden Gem valley! */
		int rx1 = SC(46), rx2 = N - SC(46);
		for (int z = 0; z < N; z++) {
			for (int x = 0; x < N; x++) {
				int w1 = abs(x - rx1) <= 2, w2 = abs(x - rx2) <= 2;
				if (w1 || w2) {
					int br = abs(z - N / 2) <= SC(6) || abs(z - SC(24)) <= 4 || abs(z - (N - SC(24))) <= 4;
					if (br) {
						gs.ttype[z][x] = TT_BRIDGE;
						gs.hgt[z][x] = 0.2f;
					} else {
						gs.ttype[z][x] = TT_WATER;
						gs.hgt[z][x] = -1.6f;
					}
				} else if (abs(x - N / 2) <= 2 && (abs(z - SC(34)) <= SC(6) || abs(z - (N - SC(34))) <= SC(6))) {
					gs.ttype[z][x] = TT_CLIFF;
					gs.hgt[z][x] = 5.4f;
				}
			}
		}
	}

	/* Symmetric natural AI Token Shard patches outside ALL 4 corners (SW, NE, NW, SE)! */
	sow_shard_patch(31, N - 20, 5, 0);      /* SW natural field 1 */
	sow_shard_patch(16, N - 42, 4, 0);      /* SW natural field 2 */
	sow_shard_patch(N - 32, 19, 5, 0);      /* NE natural field 1 */
	sow_shard_patch(N - 17, 41, 4, 0);      /* NE natural field 2 */
	if (gs.num_teams >= 3) {
		sow_shard_patch(31, 19, 5, 0);          /* NW natural field 1 */
		sow_shard_patch(16, 41, 4, 0);          /* NW natural field 2 */
	} else {
		sow_shard_patch(20, 22, 5, 1);          /* NW corner expansion Golden Gems in 1v1 */
	}
	if (gs.num_teams >= 4) {
		sow_shard_patch(N - 32, N - 20, 5, 0);  /* SE natural field 1 */
		sow_shard_patch(N - 17, N - 42, 4, 0);  /* SE natural field 2 */
	} else {
		sow_shard_patch(N - 21, N - 23, 5, 1);  /* SE corner expansion Golden Gems in 1v1/3P */
	}

	/* Mid-map Token expansions & high-yield Golden Context Gems (scaled for 128 / 192 / 256!) */
	sow_shard_patch(SC(44), N - SC(44), 4, 0);
	sow_shard_patch(N - SC(44), SC(44), 4, 0);
	sow_shard_patch(SC(48), SC(48), 4, 0);
	sow_shard_patch(N - SC(48), N - SC(48), 4, 0);
	sow_shard_patch(N / 2, N / 2, N >= 192 ? 7 : 6, 1); /* Contested central Golden Context Gems! */

	if (N >= 192 || gs.num_teams >= 3) {
		/* Side-edge Golden Context Gem contested outposts (N, S, W, E) for 4P & Mega Maps! */
		sow_shard_patch(N / 2, SC(20), 5, 1);
		sow_shard_patch(N / 2, N - SC(20), 5, 1);
		sow_shard_patch(SC(20), N / 2, 5, 1);
		sow_shard_patch(N - SC(20), N / 2, 5, 1);
	}
	if (N >= 256) {
		/* Extra deep-basin Token Shard fields for massive 256x256 Mega-Map campaigns! */
		sow_shard_patch(SC(34), SC(64), 5, 0);
		sow_shard_patch(N - SC(34), SC(64), 5, 0);
		sow_shard_patch(SC(64), SC(34), 5, 0);
		sow_shard_patch(SC(64), N - SC(34), 5, 0);
		sow_shard_patch(SC(56), SC(72), 5, 1);
		sow_shard_patch(N - SC(56), N - SC(72), 5, 1);
	}
	#undef SC
}

static void update_fow(int pteam)
{
	int N = gs.map_n;
	for (int t = 0; t < gs.num_teams; t++) {
		if (!are_allies(pteam, t))
			continue;
		for (int z = 0; z < N; z++)
			for (int x = 0; x < N; x++)
				if (fow_team_get(t, x, z) == FOW_VISIBLE)
					fow_team_set(t, x, z, FOW_SHROUD);
	}

	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active || !are_allies(pteam, b->team))
			continue;
		int r = (int)(binfo[b->type].sight + 0.5f);
		int cx = b->gx + binfo[b->type].size / 2, cz = b->gz + binfo[b->type].size / 2;
		for (int dz = -r; dz <= r; dz++) {
			for (int dx = -r; dx <= r; dx++) {
				if (dx * dx + dz * dz > r * r)
					continue;
				int gx = cx + dx, gz = cz + dz;
				if (gx >= 0 && gx < N && gz >= 0 && gz < N)
					fow_team_set(b->team, gx, gz, FOW_VISIBLE);
			}
		}
	}
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *un = &gs.units[i];
		if (!un->active || !are_allies(pteam, un->team))
			continue;
		int r = (int)(uinfo[un->type].sight + 0.5f);
		int cx = (int)(un->x / CELL), cz = (int)(un->z / CELL);
		for (int dz = -r; dz <= r; dz++) {
			for (int dx = -r; dx <= r; dx++) {
				if (dx * dx + dz * dz > r * r)
					continue;
				int gx = cx + dx, gz = cz + dz;
				if (gx >= 0 && gx < N && gz >= 0 && gz < N)
					fow_team_set(un->team, gx, gz, FOW_VISIBLE);
			}
		}
	}
}

static void spawn_corner_base(int team, int N)
{
	/* 0=SW (14, N-20), 1=NE (N-20, 14), 2=NW (14, 14), 3=SE (N-20, N-20) */
	int west = (team == 0 || team == 2);
	int south = (team == 0 || team == 3);
	int hgx = west ? 14 : (N - 20);
	int hgz = south ? (N - 20) : 14;
	int rgx = west ? 10 : (N - 15);
	float ux = west ? 20.5f : (float)(N - 21.5f);
	float uz = south ? (float)(N - 21.5f) : 19.5f;

	place_building(team, BT_HUB, hgx, hgz, 0);
	place_building(team, BT_RACK, rgx, hgz, 0);
	spawn_unit(team, UT_BOT, (ux - 1.0f) * CELL, uz * CELL);
	if (team == 0)
		spawn_unit(team, UT_BOT, (ux + 0.5f) * CELL, (uz + 0.5f) * CELL);
	spawn_unit(team, UT_SAPPER, ux * CELL, (uz - 1.0f) * CELL);
	spawn_unit(team, UT_TANK, (ux + 1.2f) * CELL, (uz + 2.5f) * CELL);
}

static void sim_init_match_ex(int player_faction, int ai_diff, int map_id, int map_n,
			      int num_teams, int team_mode, uint32_t seed, int auto_play)
{
	int classic = gs.classic_mouse;
	memset(&gs, 0, sizeof(gs));
	gs.classic_mouse = classic;
	gs.map_id = map_id < 1 ? 1 : map_id > 5 ? 5 : map_id;
	gs.map_n = (map_n >= 224) ? 256 : (map_n >= 160) ? 192 : 128;
	gs.num_teams = num_teams < 2 ? 2 : num_teams > MAX_TEAMS ? MAX_TEAMS : num_teams;
	gs.team_mode = (team_mode == TEAM_MODE_2V2 && gs.num_teams == 4) ? TEAM_MODE_2V2 : TEAM_MODE_FFA;
	gs.seed = seed;
	gs.player_ai = auto_play;

	generate_map(gs.map_id, seed);

	int f0 = player_faction ? FACTION_SYNDICATE : FACTION_FRONTIER;
	int f_opp = (f0 == FACTION_FRONTIER) ? FACTION_SYNDICATE : FACTION_FRONTIER;
	/* Balanced factions: P1=f0, P2=f_opp, P3=f_opp (mixed 2v2 tech!), P4=f0 */
	int facs[MAX_TEAMS] = {f0, f_opp, f_opp, f0};

	for (int t = 0; t < gs.num_teams; t++) {
		gs.sides[t].active = 1;
		gs.sides[t].faction = facs[t];
		gs.sides[t].u_active = -1;
		if (t == 0 && !auto_play) {
			gs.sides[t].tokens = 2500.0f;
			gs.sides[t].ai_difficulty = 1;
		} else {
			gs.sides[t].tokens = ai_diff == 2 ? 3600.0f : ai_diff == 0 ? 2000.0f : 2600.0f;
			gs.sides[t].ai_difficulty = ai_diff;
			/* Slight stagger so 4 AIs don't think on the exact same frame */
			gs.sides[t].ai_think_t = t * 0.35f;
		}
		gs.sides[t].disp_tokens = (int)gs.sides[t].tokens;
		spawn_corner_base(t, gs.map_n);
	}

	gs.alert_x = 16.0f * CELL;
	gs.alert_z = (float)(gs.map_n - 19) * CELL;
	update_fow(0);
	if (auto_play) {
		set_toast(gs.num_teams == 4 ?
			  (gs.team_mode == TEAM_MODE_2V2 ? "SPECTATOR 2V2 - WEST (SW+NW) VS EAST (NE+SE)!" :
							   "SPECTATOR 4-PLAYER FFA - FULL RADAR & FREE CAM!") :
			  "SPECTATOR MODE - FULL RADAR & FREE CAMERA [WASD/MINIMAP]");
	} else if (gs.num_teams == 4 && gs.team_mode == TEAM_MODE_2V2) {
		set_toast("2V2 COALITION: YOU (SW) + ALLY (NW) VS EAST (NE+SE)!");
	} else if (gs.num_teams > 2) {
		set_toast("MULTI-FRONT FFA - BUILD REFINERY & SECURE GEM EXPANSIONS!");
	} else {
		set_toast("BUILD TOKEN REFINERY TO START MINING AI TOKENS!");
	}
}

static void sim_init_match(int player_faction, int ai_diff, int map_id, uint32_t seed, int auto_play)
{
	sim_init_match_ex(player_faction, ai_diff, map_id, 128, 2, TEAM_MODE_FFA, seed, auto_play);
}

#include "campaign.h"

/* --- Grid BFS Next-Waypoint Pathfinder (fast & deterministic around cliffs, rivers & buildings) --- */
static void compute_waypoint(struct unit *un)
{
	/* Flying Inference Orbiters ignore terrain, water, cliffs and building footprints */
	if (unit_is_air(un->type)) {
		un->wp_x = un->goal_x;
		un->wp_z = un->goal_z;
		return;
	}
	int N = gs.map_n;
	int sx = (int)(un->x / CELL), sz = (int)(un->z / CELL);
	int tx = (int)(un->goal_x / CELL), tz = (int)(un->goal_z / CELL);
	if (tx < 1) tx = 1;
	if (tx >= N - 1) tx = N - 2;
	if (tz < 1) tz = 1;
	if (tz >= N - 1) tz = N - 2;

	/* If target tile is occupied (e.g. building or water), find nearest passable neighbor */
	if (!tile_passable_for(un->team, tx, tz)) {
		int found = 0;
		for (int r = 1; r <= 5 && !found; r++) {
			for (int dz = -r; dz <= r && !found; dz++) {
				for (int dx = -r; dx <= r && !found; dx++) {
					if (tile_passable_for(un->team, tx + dx, tz + dz)) {
						tx += dx, tz += dz;
						found = 1;
					}
				}
			}
		}
	}
	if (abs(sx - tx) <= 1 && abs(sz - tz) <= 1) {
		un->wp_x = un->goal_x;
		un->wp_z = un->goal_z;
		return;
	}

	/* Straight line clear check first (90% of open-ground moves take 0 BFS work!) */
	{
		int clear = 1;
		float dx = (float)(tx - sx), dz = (float)(tz - sz);
		int steps = abs(tx - sx) > abs(tz - sz) ? abs(tx - sx) : abs(tz - sz);
		for (int s = 1; s <= steps; s++) {
			int cx = sx + (int)(dx * s / steps);
			int cz = sz + (int)(dz * s / steps);
			if (!tile_passable_for(un->team, cx, cz)) {
				clear = 0;
				break;
			}
		}
		if (clear) {
			un->wp_x = un->goal_x;
			un->wp_z = un->goal_z;
			return;
		}
	}

	/* Bounded 8-way BFS from goal -> start across 128x128, 192x192 or 256x256 */
	static int16_t dist[MAX_MAP_N][MAX_MAP_N];
	static uint16_t q[MAX_MAP_N * MAX_MAP_N];
	for (int z = 0; z < N; z++)
		for (int x = 0; x < N; x++)
			dist[z][x] = -1;
	int qh = 0, qt = 0;
	int budget = N >= 256 ? 24000 : N >= 192 ? 15000 : 9000;
	dist[tz][tx] = 0;
	q[qt++] = (uint16_t)(tz * N + tx);
	static const int dirs[8][2] = {{0, 1}, {0, -1}, {1, 0}, {-1, 0}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
	while (qh < qt && qh < budget) {
		uint16_t cur = q[qh++];
		int cx = cur % N, cz = cur / N;
		if (cx == sx && cz == sz)
			break;
		int nd = dist[cz][cx] + 1;
		for (int d = 0; d < 8; d++) {
			int nx = cx + dirs[d][0], nz = cz + dirs[d][1];
			if (nx < 1 || nx >= N - 1 || nz < 1 || nz >= N - 1)
				continue;
			if (dist[nz][nx] != -1)
				continue;
			if (!tile_passable_for(un->team, nx, nz) && !(nx == sx && nz == sz))
				continue;
			/* Prevent diagonal corner-cutting across building/water corners */
			if (d >= 4 && (!tile_passable_for(un->team, cx + dirs[d][0], cz) ||
					!tile_passable_for(un->team, cx, cz + dirs[d][1])))
				continue;
			dist[nz][nx] = (int16_t)nd;
			q[qt++] = (uint16_t)(nz * N + nx);
		}
	}
	if (dist[sz][sx] < 0) {
		un->wp_x = un->goal_x;
		un->wp_z = un->goal_z;
		return;
	}
	int wx = sx, wz = sz;
	for (int step = 0; step < 3; step++) {
		int best_d = dist[wz][wx], bx = wx, bz = wz;
		for (int d = 0; d < 8; d++) {
			int nx = wx + dirs[d][0], nz = wz + dirs[d][1];
			if (nx >= 1 && nx < N - 1 && nz >= 1 && nz < N - 1 &&
			    dist[nz][nx] >= 0 && dist[nz][nx] < best_d) {
				best_d = dist[nz][nx];
				bx = nx, bz = nz;
			}
		}
		wx = bx, wz = bz;
		if (best_d == 0)
			break;
	}
	un->wp_x = (wx + 0.5f) * CELL;
	un->wp_z = (wz + 0.5f) * CELL;
}

/* --- Superweapon Strike (`git push --force` / `kill -9`) --- */
static void fire_superweapon(int team, float wx, float wz)
{
	struct side *s = &gs.sides[team];
	if (!s->super_ready)
		return;
	s->super_ready = 0;
	s->super_prog = 0.0f;
	cnc_sfx(SFX_SUPER);
	gs.alert_x = wx, gs.alert_z = wz, gs.alert_ping_t = 3.6f;

	uint32_t col = (s->faction == FACTION_FRONTIER) ? 0x58f8ffU : 0xff3868U;
	float gy = terrain_y(wx, wz);
	spawn_beam(wx, gy + 95.0f, wz, wx, gy, wz, 1.35f, col, s->faction == FACTION_SYNDICATE);
	spawn_explosion(wx, gy, wz, 2.8f, 1);

	float rad2 = 42.0f * 42.0f;
	for (int i = 0; i < MAX_UNITS; i++) {
		struct unit *u = &gs.units[i];
		if (!u->active || !are_enemies(team, u->team))
			continue;
		float dx = u->x - wx, dz = u->z - wz;
		float d2 = dx * dx + dz * dz;
		if (d2 < rad2) {
			int dmg = (int)(480.0f * (1.0f - d2 / (rad2 * 1.15f)));
			u->hp -= dmg;
			u->flash = 0.4f;
			if (u->hp <= 0) {
				spawn_explosion(u->x, u->y, u->z, 1.0f, 0);
				u->active = 0;
			}
		}
	}
	for (int i = 0; i < MAX_BLDGS; i++) {
		struct bldg *b = &gs.bldgs[i];
		if (!b->active || !are_enemies(team, b->team))
			continue;
		float dx = b->x - wx, dz = b->z - wz;
		float d2 = dx * dx + dz * dz;
		if (d2 < rad2 * 1.2f) {
			b->hp -= 540;
			b->flash = 0.4f;
			if (b->hp <= 0)
				destroy_building(i);
		}
	}
	set_toast(s->faction == FACTION_FRONTIER ? "ORBITAL GIT PUSH --FORCE DEPLOYED!" : "KILL -9 OOM STRIKE DETONATED!");
}

/* --- Veterancy Promotion & Weapon Impact --- */
static void award_unit_xp(int uid, int add_xp)
{
	if (uid < 0 || uid >= MAX_UNITS || !gs.units[uid].active || add_xp <= 0)
		return;
	struct unit *u = &gs.units[uid];
	if (u->rank >= 2 || u->type == UT_HARVESTER || u->type == UT_ENGINEER || u->type == UT_INIT_RIG)
		return;
	int nxt = (int)u->xp + add_xp;
	u->xp = (uint16_t)(nxt > 60000 ? 60000 : nxt);
	int vet_th = uinfo[u->type].cost / 3 + 40;
	int eli_th = uinfo[u->type].cost * 4 / 5 + 100;
	int new_rank = (u->xp >= eli_th) ? 2 : (u->xp >= vet_th) ? 1 : 0;
	if (new_rank > u->rank) {
		u->rank = (uint8_t)new_rank;
		int base_hp = uinfo[u->type].hp;
		u->max_hp = new_rank >= 2 ? (base_hp * 14 / 10) : (base_hp * 12 / 10);
		u->hp += u->max_hp * 3 / 10;
		if (u->hp > u->max_hp)
			u->hp = u->max_hp;
		for (int k = 0; k < 10; k++) {
			float a = k * (TAU / 10.0f);
			spawn_part(u->x + cosf(a) * 2.0f, u->y + 2.2f, u->z + sinf(a) * 2.0f,
				   cosf(a) * 3.5f, 9.0f + rndf() * 5.0f, sinf(a) * 3.5f,
				   1.5f, 0.65f, 0xffdf48U, 1);
		}
		if (u->team == 0 && !gs.player_ai) {
			char pmsg[64];
			cnc_sfx(SFX_BUILD_READY);
			cnc_fmt(pmsg, sizeof(pmsg), "%s PROMOTED TO %s!",
				uinfo[u->type].short_name, new_rank >= 2 ? "ELITE" : "VETERAN");
			set_toast(pmsg);
		}
	}
}

static void apply_damage_at(int atk_team, int atk_uid, float x, float z, int dmg, int splash, int direct_u, int direct_b)
{
	(void)atk_team;
	if (atk_uid >= 0)
		award_unit_xp(atk_uid, dmg / 8 + 1);
	if (direct_u >= 0 && direct_u < MAX_UNITS && gs.units[direct_u].active) {
		struct unit *u = &gs.units[direct_u];
		u->hp -= dmg;
		u->flash = 0.22f;
		if (u->team == 0 && !gs.player_ai) {
			if (u->type == UT_HARVESTER)
				player_alert(ALERT_HARV_ATK, "SCRAPER RIG UNDER ATTACK!", u->x, u->z);
			else
				player_alert(ALERT_UNDER_ATK, "UNIT UNDER ATTACK!", u->x, u->z);
		}
		if (u->hp <= 0) {
			award_unit_xp(atk_uid, uinfo[u->type].cost / 8 + 15);
			if (u->team == 0 && !gs.player_ai) {
				char msg[64];
				cnc_fmt(msg, sizeof(msg), "%s LOST!", uinfo[u->type].short_name);
				player_alert(ALERT_UNIT_LOST, msg, u->x, u->z);
			}
			spawn_explosion(u->x, u->y, u->z, uinfo[u->type].from_foundry || unit_is_air(u->type) ? 1.0f : 0.55f,
					uinfo[u->type].from_foundry || unit_is_air(u->type));
			if (uinfo[u->type].from_foundry || unit_is_air(u->type))
				cnc_sfx(SFX_EXPLODE);
			u->active = 0;
		}
	} else if (direct_b >= 0 && direct_b < MAX_BLDGS && gs.bldgs[direct_b].active) {
		struct bldg *b = &gs.bldgs[direct_b];
		b->hp -= dmg;
		b->flash = 0.20f;
		if (b->team == 0 && !gs.player_ai) {
			if (b->type == BT_HUB || b->type == BT_REFINERY || b->type == BT_FOUNDRY)
				player_alert(ALERT_BASE_ATK, "BASE UNDER ATTACK!", b->x, b->z);
			else
				player_alert(ALERT_UNDER_ATK, "STRUCTURE UNDER ATTACK!", b->x, b->z);
		}
		if (b->hp <= 0) {
			award_unit_xp(atk_uid, binfo[b->type].cost / 10 + 20);
			destroy_building(direct_b);
		}
	}

	if (splash > 0) {
		float r = splash == 2 ? 15.0f : 8.5f;
		float r2 = r * r;
		for (int i = 0; i < MAX_UNITS; i++) {
			if (i == direct_u || !gs.units[i].active || !are_enemies(atk_team, gs.units[i].team))
				continue;
			float dx = gs.units[i].x - x, dz = gs.units[i].z - z;
			if (dx * dx + dz * dz < r2) {
				gs.units[i].hp -= dmg / 2;
				gs.units[i].flash = 0.18f;
				if (gs.units[i].hp <= 0) {
					award_unit_xp(atk_uid, uinfo[gs.units[i].type].cost / 10 + 10);
					spawn_explosion(gs.units[i].x, gs.units[i].y, gs.units[i].z, 0.7f, 0);
					gs.units[i].active = 0;
				}
			}
		}
	}
}

static void fire_projectile(int team, int src_uid, float x0, float y0, float z0, float tx, float ty, float tz,
			    int dmg, int splash, float spd, float arc, uint32_t col)
{
	for (int i = 0; i < MAX_PROJS; i++) {
		if (!gs.projs[i].active) {
			float dx = tx - x0, dz = tz - z0;
			float d = sqrtf(dx * dx + dz * dz);
			if (d < 1.0f) d = 1.0f;
			gs.projs[i] = (struct proj){1, (uint8_t)team, (uint8_t)splash, (int16_t)src_uid, dmg,
						    x0, y0, z0, tx, ty, tz, spd, arc, 0.0f, d, col};
			return;
		}
	}
}

/* --- Production Queues (Shared by Human Player & Skirmish AI) --- */
static void start_bldg_prod(int team, int bt)
{
	struct side *s = &gs.sides[team];
	if (!can_build_bldg(team, bt))
		return;
	if (s->b_queue == bt) {
		if (s->b_paused)
			s->b_paused = 0;
		return;
	}
	if (s->b_queue == 0) {
		s->b_queue = bt;
		s->b_prog = 0.0f;
		s->b_ready = 0;
		s->b_paused = 0;
	}
}

static void cancel_bldg_prod(int team)
{
	struct side *s = &gs.sides[team];
	if (!s->b_queue)
		return;
	if (!s->b_paused && !s->b_ready) {
		s->b_paused = 1;
		return;
	}
	s->tokens += s->b_prog;
	if (s->tokens > s->max_tokens)
		s->tokens = (float)s->max_tokens;
	s->b_queue = 0, s->b_prog = 0.0f, s->b_ready = 0, s->b_paused = 0;
	if (team == 0 && gs.cursor_mode == MODE_PLACE)
		gs.cursor_mode = MODE_NORMAL;
}

static void queue_unit_prod(int team, int ut, int count)
{
	struct side *s = &gs.sides[team];
	if (!can_build_unit(team, ut))
		return;
	if (s->u_qcount[ut] + count > 9)
		count = 9 - s->u_qcount[ut];
	if (count <= 0)
		return;
	s->u_qcount[ut] += count;
	if (s->u_active < 0 || s->u_qcount[s->u_active] == 0) {
		s->u_active = ut;
		s->u_prog = 0.0f;
	}
}

static void cancel_unit_prod(int team, int ut)
{
	struct side *s = &gs.sides[team];
	if (s->u_qcount[ut] <= 0)
		return;
	s->u_qcount[ut]--;
	if (s->u_active == ut && s->u_qcount[ut] == 0) {
		s->tokens += s->u_prog;
		s->u_prog = 0.0f;
		s->u_active = -1;
		for (int i = 0; i < UT_COUNT; i++) {
			if (s->u_qcount[i] > 0) {
				s->u_active = i;
				break;
			}
		}
	}
}

/* --- Skirmish AI Brain (Builds Base, Harvests, Defends & Launches Combined-Arms Waves) --- */
static int ai_count_bldg(int team, int bt)
{
	int c = 0;
	for (int i = 0; i < MAX_BLDGS; i++)
		if (gs.bldgs[i].active && gs.bldgs[i].team == team && gs.bldgs[i].type == bt)
			c++;
	return c;
}

static int ai_count_unit(int team, int ut)
{
	int c = 0;
	for (int i = 0; i < MAX_UNITS; i++)
		if (gs.units[i].active && gs.units[i].team == team && gs.units[i].type == ut)
			c++;
	return c;
}

static int ai_fort_adjacent(int team, int gx, int gz)
{
	static const int d[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
	for (int k = 0; k < 4; k++) {
		int nx = gx + d[k][0], nz = gz + d[k][1];
		if (nx < 0 || nz < 0 || nx >= gs.map_n || nz >= gs.map_n)
			continue;
		int bid = gs.bldg_occ[nz][nx];
		if (bid >= 0 && gs.bldgs[bid].active && gs.bldgs[bid].team == team &&
		    (bldg_is_fort(gs.bldgs[bid].type) || gs.bldgs[bid].type == BT_TURRET ||
		     gs.bldgs[bid].type == BT_SPIRE || gs.bldgs[bid].type == BT_COIL ||
		     gs.bldgs[bid].type == BT_SAM))
			return 1;
	}
	return 0;
}

static void ai_auto_place(int team, int bt)
{
	int N = gs.map_n;
	/* Spiral search out from Main Branch Hub for a clean buildable spot */
	int cx = (team == 0 || team == 2) ? 15 : (N - 19);
	int cz = (team == 0 || team == 3) ? (N - 19) : 15;
	for (int i = 0; i < MAX_BLDGS; i++) {
		if (gs.bldgs[i].active && gs.bldgs[i].team == team && gs.bldgs[i].type == BT_HUB) {
			cx = gs.bldgs[i].gx + 1;
			cz = gs.bldgs[i].gz + 1;
			break;
		}
	}
	/* Bias defense towers / fortifications toward map center! */
	if (bt == BT_TURRET || bt == BT_SPIRE || bt == BT_COIL || bt == BT_SAM || bldg_is_fort(bt)) {
		cx += (N / 2 - cx) / 5;
		cz += (N / 2 - cz) / 5;
	}
	/* Walls/gates: prefer chaining onto existing fort line */
	if (bldg_is_fort(bt)) {
		for (int r = 2; r <= 16; r++) {
			for (int dz = -r; dz <= r; dz++) {
				for (int dx = -r; dx <= r; dx++) {
					if (abs(dx) != r && abs(dz) != r)
						continue;
					int gx = cx + dx, gz = cz + dz;
					if (!can_place_at(team, bt, gx, gz))
						continue;
					if (ai_count_bldg(team, BT_WALL) + ai_count_bldg(team, BT_GATE) > 0 &&
					    !ai_fort_adjacent(team, gx, gz))
						continue;
					place_building(team, bt, gx, gz, 1);
					gs.sides[team].b_queue = 0;
					gs.sides[team].b_ready = 0;
					gs.sides[team].b_prog = 0.0f;
					return;
				}
			}
		}
	}
	for (int r = 2; r <= 18; r++) {
		for (int dz = -r; dz <= r; dz += 2) {
			for (int dx = -r; dx <= r; dx += 2) {
				int gx = cx + dx, gz = cz + dz;
				if (can_place_at(team, bt, gx, gz)) {
					place_building(team, bt, gx, gz, 1);
					gs.sides[team].b_queue = 0;
					gs.sides[team].b_ready = 0;
					gs.sides[team].b_prog = 0.0f;
					return;
				}
			}
		}
	}
}

/* Pick a living hostile team for AI superweapon / attack wave (spreads combat across all fronts in 4P!) */
static int ai_pick_foe_team(int team)
{
	int foes[MAX_TEAMS], nf = 0;
	for (int t = 0; t < gs.num_teams; t++) {
		if (gs.sides[t].active && !gs.sides[t].eliminated && are_enemies(team, t))
			foes[nf++] = t;
	}
	if (nf == 0)
		return -1;
	return foes[rnd() % (uint32_t)nf];
}

static int ai_is_combat(int ut)
{
	return ut != UT_HARVESTER && ut != UT_INIT_RIG && ut != UT_ENGINEER;
}

static void ai_send_idle_combat(int team, float tx, float tz, int max_n, int include_air)
{
	int n = 0;
	for (int i = 0; i < MAX_UNITS && n < max_n; i++) {
		struct unit *u = &gs.units[i];
		if (!u->active || u->team != team || !ai_is_combat(u->type))
			continue;
		if (!include_air && unit_is_air(u->type))
			continue;
		if (u->order != UORDER_IDLE && u->order != UORDER_MOVE)
			continue;
		u->order = UORDER_AMOVE;
		u->goal_x = tx + (rndf() - 0.5f) * 16.0f;
		u->goal_z = tz + (rndf() - 0.5f) * 16.0f;
		u->repath_t = 0.0f;
		n++;
	}
}

static int ai_threat_near(int team, float wx, float wz, float rad)
{
	float r2 = rad * rad;
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *u = &gs.units[i];
		if (!u->active || !are_enemies(team, u->team))
			continue;
		float dx = u->x - wx, dz = u->z - wz;
		if (dx * dx + dz * dz < r2)
			return 1;
	}
	return 0;
}

static void ai_tick(int team, float dt)
{
	struct side *s = &gs.sides[team];
	s->ai_think_t -= dt;
	s->ai_wave_t += dt;
	s->ai_scout_t += dt;
	if (s->ai_think_t > 0.0f)
		return;
	s->ai_think_t = (s->ai_difficulty == 2) ? 1.0f : (s->ai_difficulty == 0) ? 2.5f : 1.6f;

	/* Auto-repair damaged buildings if rich */
	if (s->tokens > 600.0f) {
		for (int i = 0; i < MAX_BLDGS; i++)
			if (gs.bldgs[i].active && gs.bldgs[i].team == team && gs.bldgs[i].hp < gs.bldgs[i].max_hp * 3 / 4)
				gs.bldgs[i].repairing = 1;
	}

	/* Place ready building immediately */
	if (s->b_ready && s->b_queue > 0)
		ai_auto_place(team, s->b_queue);

	/* --- Defend: escort harvesters & react when base is pressured --- */
	{
		float hub_x = -1.0f, hub_z = -1.0f;
		for (int i = 0; i < MAX_BLDGS; i++) {
			if (gs.bldgs[i].active && gs.bldgs[i].team == team && gs.bldgs[i].type == BT_HUB) {
				hub_x = gs.bldgs[i].x, hub_z = gs.bldgs[i].z;
				break;
			}
		}
		if (hub_x >= 0.0f && ai_threat_near(team, hub_x, hub_z, 95.0f))
			ai_send_idle_combat(team, hub_x, hub_z, s->ai_difficulty == 2 ? 6 : 4, 1);
		for (int i = 0; i < MAX_UNITS; i++) {
			const struct unit *h = &gs.units[i];
			if (!h->active || h->team != team || h->type != UT_HARVESTER)
				continue;
			if (ai_threat_near(team, h->x, h->z, 55.0f))
				ai_send_idle_combat(team, h->x, h->z, 3, 0);
		}
	}

	/* Periodic scout: send Autobot / Orbiter toward mid or a foe corner */
	if (s->ai_scout_t >= (s->ai_difficulty == 2 ? 22.0f : 34.0f)) {
		s->ai_scout_t = 0.0f;
		int foe = ai_pick_foe_team(team);
		float tx = (gs.map_n * 0.5f) * CELL, tz = (gs.map_n * 0.5f) * CELL;
		if (foe >= 0) {
			for (int i = 0; i < MAX_BLDGS; i++) {
				if (gs.bldgs[i].active && gs.bldgs[i].team == foe && gs.bldgs[i].type == BT_HUB) {
					tx = gs.bldgs[i].x, tz = gs.bldgs[i].z;
					break;
				}
			}
		}
		for (int i = 0; i < MAX_UNITS; i++) {
			struct unit *u = &gs.units[i];
			if (!u->active || u->team != team || u->order != UORDER_IDLE)
				continue;
			if (u->type == UT_BOT || u->type == UT_ORBITER || u->type == UT_BUGGY) {
				u->order = UORDER_AMOVE;
				u->goal_x = tx + (rndf() - 0.5f) * 40.0f;
				u->goal_z = tz + (rndf() - 0.5f) * 40.0f;
				u->repath_t = 0.0f;
				break;
			}
		}
	}

	/* Choose next infrastructure structure to build */
	if (s->b_queue == 0 && s->has_hub) {
		int sig_def = (s->faction == FACTION_FRONTIER) ? BT_SPIRE : BT_COIL;
		int want = 0;
		int enemy_air = 0;
		for (int i = 0; i < MAX_UNITS; i++)
			if (gs.units[i].active && are_enemies(team, gs.units[i].team) && unit_is_air(gs.units[i].type))
				enemy_air = 1;
		if (s->power_out < s->power_use + 30)
			want = BT_RACK;
		else if (ai_count_bldg(team, BT_REFINERY) < 1)
			want = BT_REFINERY;
		else if (ai_count_bldg(team, BT_CLI) < 1)
			want = BT_CLI;
		else if (ai_count_bldg(team, BT_FOUNDRY) < 1)
			want = BT_FOUNDRY;
		else if (ai_count_bldg(team, BT_TURRET) < 2 && s->tokens > 500.0f)
			want = BT_TURRET;
		else if (ai_count_bldg(team, BT_TURRET) >= 1 && ai_count_bldg(team, BT_WALL) < 6 &&
			 s->tokens > 350.0f && can_build_bldg(team, BT_WALL))
			want = BT_WALL;
		else if (ai_count_bldg(team, BT_WALL) >= 3 && ai_count_bldg(team, BT_GATE) < 1 &&
			 s->tokens > 200.0f && can_build_bldg(team, BT_GATE))
			want = BT_GATE;
		else if (ai_count_bldg(team, BT_REFINERY) < 2 && s->tokens > 1050.0f)
			want = BT_REFINERY;
		else if (ai_count_bldg(team, BT_RADAR) < 1 && s->tokens > 700.0f)
			want = BT_RADAR;
		else if ((enemy_air || s->ai_difficulty >= 1) && ai_count_bldg(team, BT_SAM) < (enemy_air ? 3 : 1) &&
			 can_build_bldg(team, BT_SAM) && s->tokens > 700.0f)
			want = BT_SAM;
		else if (ai_count_bldg(team, BT_WALL) < 10 && s->ai_difficulty >= 1 && s->tokens > 500.0f &&
			 can_build_bldg(team, BT_WALL))
			want = BT_WALL;
		else if (ai_count_bldg(team, sig_def) < 3 && can_build_bldg(team, sig_def) && s->tokens > 1000.0f)
			want = sig_def;
		else if (ai_count_bldg(team, BT_LAB) < 1 && can_build_bldg(team, BT_LAB) && s->tokens > 1200.0f)
			want = BT_LAB;
		else if (ai_count_bldg(team, BT_REFINERY) < 3 && s->tokens > 1400.0f)
			want = BT_REFINERY;
		else if (s->tokens > s->max_tokens - 250)
			want = BT_SILO;
		if (want && can_build_bldg(team, want))
			start_bldg_prod(team, want);
	}

	/* Queue AI Agents (harvesters first, then mixed arms + orbiters) */
	int total_q = 0;
	for (int i = 0; i < UT_COUNT; i++)
		total_q += s->u_qcount[i];
	if (total_q < 2) {
		int harvs = ai_count_unit(team, UT_HARVESTER);
		int want_harv = (s->ai_difficulty == 2) ? 4 : 3;
		if (s->has_foundry && harvs < want_harv && s->tokens > 650.0f) {
			queue_unit_prod(team, UT_HARVESTER, 1);
		} else if (s->tokens > 380.0f) {
			int r = (int)(rnd() % 12);
			int t3 = (s->faction == FACTION_FRONTIER) ? UT_JUGGERNAUT : UT_STEALTH;
			if (can_build_unit(team, UT_ORBITER) && ai_count_unit(team, UT_ORBITER) < 2 && r < 3 && s->tokens > 850.0f)
				queue_unit_prod(team, UT_ORBITER, 1);
			else if (can_build_unit(team, t3) && r < 5 && s->tokens > 1000.0f)
				queue_unit_prod(team, t3, 1);
			else if (can_build_unit(team, UT_ARTY) && r == 5)
				queue_unit_prod(team, UT_ARTY, 1);
			else if (can_build_unit(team, UT_TANK) && r < 9)
				queue_unit_prod(team, UT_TANK, 1);
			else if (can_build_unit(team, UT_BUGGY) && r == 9)
				queue_unit_prod(team, UT_BUGGY, 1);
			else if (s->has_cli)
				queue_unit_prod(team, (r & 1) ? UT_SAPPER : UT_BOT, 1);
		}
	}

	/* Fire superweapon on Hard / Normal when ready */
	if (s->super_ready && s->ai_difficulty >= 1) {
		int foe = ai_pick_foe_team(team);
		if (foe >= 0) {
			for (int i = 0; i < MAX_BLDGS; i++) {
				if (gs.bldgs[i].active && gs.bldgs[i].team == foe &&
				    (gs.bldgs[i].type == BT_FOUNDRY || gs.bldgs[i].type == BT_HUB)) {
					fire_superweapon(team, gs.bldgs[i].x, gs.bldgs[i].z);
					break;
				}
			}
		}
	}

	/* Launch coordinated attack wave when enough combat agents are ready! */
	int ready_combat = 0;
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *u = &gs.units[i];
		if (u->active && u->team == team && ai_is_combat(u->type) && u->order == UORDER_IDLE)
			ready_combat++;
	}
	float wave_interval = (s->ai_difficulty == 2) ? 30.0f : (s->ai_difficulty == 0) ? 56.0f : 42.0f;
	int wave_min = (s->ai_difficulty == 2) ? 4 : (s->ai_difficulty == 0) ? 3 : 4;
	if (ready_combat >= wave_min && s->ai_wave_t >= wave_interval) {
		s->ai_wave_t = 0.0f;
		int foe = ai_pick_foe_team(team);
		float tx = (gs.map_n * 0.5f) * CELL, tz = (gs.map_n * 0.5f) * CELL;
		int found_tgt = 0;
		if (foe >= 0) {
			for (int i = 0; i < MAX_BLDGS; i++) {
				if (gs.bldgs[i].active && gs.bldgs[i].team == foe) {
					tx = gs.bldgs[i].x, tz = gs.bldgs[i].z;
					found_tgt = 1;
					if (gs.bldgs[i].type == BT_REFINERY || gs.bldgs[i].type == BT_HUB)
						break;
				}
			}
			if (!found_tgt) {
				for (int i = 0; i < MAX_UNITS; i++) {
					if (gs.units[i].active && gs.units[i].team == foe) {
						tx = gs.units[i].x, tz = gs.units[i].z;
						break;
					}
				}
			}
		}
		ai_send_idle_combat(team, tx, tz, 99, 1);
	}
}

/* --- Master Simulation Step --- */
static void sim_tick(float dt)
{
	int N = gs.map_n;
	gs.time += dt;
	if (gs.toast_t > 0.0f)
		gs.toast_t -= dt;
	if (gs.alert_ping_t > 0.0f)
		gs.alert_ping_t -= dt;
	for (int e = 0; e < ALERT_COUNT; e++)
		if (gs.alert_cd[e] > 0.0f)
			gs.alert_cd[e] -= dt;
	/* Freeze the battlefield while the mission briefing overlay is up */
	if (gs.briefing_open)
		return;
	/* Captures below and the campaign objectives can win the mission too: section 5 compares with this */
	int prev_victory = gs.victory;

	/* Regrow Token Shards slowly around Data Stream Vents */
	gs.vent_t += dt;
	if (gs.vent_t >= 6.0f) {
		gs.vent_t = 0.0f;
		for (int v = 0; v < gs.n_vents; v++) {
			int gx = gs.vent_gx[v] + (int)(rnd() % 5) - 2;
			int gz = gs.vent_gz[v] + (int)(rnd() % 5) - 2;
			if (gx >= 2 && gx < N - 2 && gz >= 2 && gz < N - 2 &&
			    gs.ttype[gz][gx] == TT_GROUND && gs.bldg_occ[gz][gx] < 0 && gs.shards[gz][gx] < 450) {
				gs.shards[gz][gx] += 45;
			}
		}
	}

	/* 1. Side Economy, Production Queues & Superweapon Timers */
	for (int t = 0; t < gs.num_teams; t++) {
		struct side *s = &gs.sides[t];
		if (!s->active)
			continue;
		refresh_side_tech(t);
		if (t == 0 && !gs.player_ai) {
			if (s->low_power && !gs.was_low_power)
				player_alert(ALERT_LOW_POWER, "LOW COMPUTE POWER - BUILD GPU RACKS!", -1.0f, -1.0f);
			gs.was_low_power = (uint8_t)s->low_power;
		}
		if (s->tokens > (float)s->max_tokens)
			s->tokens = (float)s->max_tokens;
		/* Smooth rolling token counter! */
		int target_tok = (int)(s->tokens + 0.5f);
		if (s->disp_tokens != target_tok) {
			int step = (int)(dt * 650.0f) + 1;
			if (s->disp_tokens < target_tok)
				s->disp_tokens = (s->disp_tokens + step > target_tok) ? target_tok : s->disp_tokens + step;
			else
				s->disp_tokens = (s->disp_tokens - step < target_tok) ? target_tok : s->disp_tokens - step;
		}

		float build_rate = (s->low_power ? 42.0f : 95.0f) * dt;
		if (s->faction == FACTION_SYNDICATE)
			build_rate *= 1.12f;

		/* Building Queue */
		if (s->b_queue > 0 && !s->b_ready && !s->b_paused) {
			if (!can_build_bldg(t, s->b_queue)) {
				cancel_bldg_prod(t);
			} else {
				float need = (float)binfo[s->b_queue].cost - s->b_prog;
				float spend = build_rate < need ? build_rate : need;
				if (spend > s->tokens)
					spend = s->tokens;
				s->tokens -= spend;
				s->b_prog += spend;
				if (s->b_prog + 0.05f >= (float)binfo[s->b_queue].cost) {
					s->b_prog = (float)binfo[s->b_queue].cost;
					s->b_ready = 1;
					if (t == 0 && !gs.player_ai) {
						cnc_sfx(SFX_BUILD_READY);
						set_toast("CONSTRUCTION COMPLETE - SELECT LOCATION!");
					}
				}
			}
		}

		/* Unit Queue */
		if (s->u_active >= 0 && s->u_qcount[s->u_active] > 0) {
			int ut = s->u_active;
			if (!can_build_unit(t, ut)) {
				/* Drop the whole batch: with one left, cancel_unit_prod refunds the progress
				 * and moves the queue on to the next queued type */
				s->u_qcount[ut] = 1;
				cancel_unit_prod(t, ut);
			} else {
				float need = (float)uinfo[ut].cost - s->u_prog;
				float spend = build_rate < need ? build_rate : need;
				if (spend > s->tokens)
					spend = s->tokens;
				s->tokens -= spend;
				s->u_prog += spend;
				if (s->u_prog + 0.05f >= (float)uinfo[ut].cost) {
					/* Find producing Prompt CLI or Agent Foundry */
					int fac_type = uinfo[ut].from_foundry ? BT_FOUNDRY : BT_CLI;
					float sx = ((t == 0 || t == 2) ? 16.0f : (float)(N - 18)) * CELL;
					float sz = ((t == 0 || t == 3) ? (float)(N - 17) : 18.0f) * CELL;
					float rx = sx, rz = sz;
					for (int i = 0; i < MAX_BLDGS; i++) {
						if (gs.bldgs[i].active && gs.bldgs[i].team == t && gs.bldgs[i].type == fac_type) {
							sx = gs.bldgs[i].x;
							sz = (gs.bldgs[i].gz + binfo[fac_type].size + 0.6f) * CELL;
							rx = gs.bldgs[i].rally_x;
							rz = gs.bldgs[i].rally_z;
							break;
						}
					}
					int uid = spawn_unit(t, ut, sx, sz);
					if (uid >= 0 && ut != UT_HARVESTER) {
						gs.units[uid].order = UORDER_MOVE;
						gs.units[uid].goal_x = rx;
						gs.units[uid].goal_z = rz;
					}
					s->u_prog = 0.0f;
					s->u_qcount[ut]--;
					if (t == 0 && !gs.player_ai)
						cnc_sfx(SFX_BUILD_READY);
					if (s->u_qcount[ut] == 0) {
						s->u_active = -1;
						for (int k = 0; k < UT_COUNT; k++) {
							if (s->u_qcount[k] > 0) {
								s->u_active = k;
								break;
							}
						}
					}
				}
			}
		}

		/* Superweapon charging */
		if (s->has_lab && !s->low_power && !s->super_ready) {
			s->super_prog += dt;
			if (s->super_prog >= SUPER_CHARGE_TIME) {
				s->super_prog = SUPER_CHARGE_TIME;
				s->super_ready = 1;
				if (t == 0 && !gs.player_ai) {
					cnc_sfx(SFX_BUILD_READY);
					set_toast("SUPERWEAPON READY!");
				}
			}
		}
	}

	/* Run Skirmish AI for AI players (Teams 1..num_teams-1, plus Team 0 in Spectator!) */
	for (int t = 0; t < gs.num_teams; t++) {
		if (!gs.sides[t].active || gs.sides[t].eliminated)
			continue;
		if (t > 0 || gs.player_ai)
			ai_tick(t, dt);
	}

	/* 2. Update Buildings (Repairs, Guardrail Turrets, Alignment Spires & Overclock Coils) */
	float combat_heat = 0.0f;
	for (int i = 0; i < MAX_BLDGS; i++) {
		struct bldg *b = &gs.bldgs[i];
		if (!b->active)
			continue;
		if (b->flash > 0.0f)
			b->flash -= dt;
		if (b->cd > 0.0f)
			b->cd -= dt;
		if (b->build_anim < 1.0f) {
			b->build_anim += dt * 0.95f;
			if ((rnd() & 7) == 0) {
				float hw = binfo[b->type].size * CELL * 0.45f;
				spawn_part(b->x + (rndf() - 0.5f) * hw * 2.0f, b->y + 0.6f, b->z + (rndf() - 0.5f) * hw * 2.0f,
					   (rndf() - 0.5f) * 3.0f, 5.5f + rndf() * 4.0f, (rndf() - 0.5f) * 3.0f,
					   1.1f, 0.32f, 0x58f8ffU, 1);
			}
			if (b->build_anim >= 1.0f)
				b->build_anim = 1.0f;
			continue; /* still deploying! */
		}

		/* Active Repair */
		if (b->repairing) {
			if (b->hp >= b->max_hp) {
				b->hp = b->max_hp;
				b->repairing = 0;
			} else if (gs.sides[b->team].tokens >= 2.0f) {
				int add = (int)(45.0f * dt) + 1;
				gs.sides[b->team].tokens -= add * 0.35f;
				b->hp = (b->hp + add > b->max_hp) ? b->max_hp : b->hp + add;
			}
		}

		/* Smoke puffs on heavily damaged buildings */
		if (b->hp < b->max_hp / 2 && (rnd() & 31) == 0)
			spawn_part(b->x + (rndf() - 0.5f) * 6.0f, b->y + 5.0f, b->z + (rndf() - 0.5f) * 6.0f,
				   0.5f, 4.5f, 0.2f, 2.0f, 0.8f, 0x30343cU, 0);

		/* Defense Towers (Guardrail, Spire, Coil, Packet Filter SAM) */
		float rng = binfo[b->type].range;
		if (rng > 1.0f) {
			/* Alignment Spire & Overclock Coil require full Compute Power! */
			if ((b->type == BT_SPIRE || b->type == BT_COIL) && gs.sides[b->team].low_power)
				continue;
			int best_u = -1;
			float best_sc = 1e12f;
			for (int u = 0; u < MAX_UNITS; u++) {
				const struct unit *un = &gs.units[u];
				if (!un->active || !are_enemies(b->team, un->team))
					continue;
				/* SAM specializes vs air; Guardrail can engage both; Spire/Coil prefer ground but can hit air */
				if (binfo[b->type].anti_air && !unit_is_air(un->type))
					continue;
				float dx = un->x - b->x, dz = un->z - b->z;
				float d2 = dx * dx + dz * dz;
				if (d2 > rng * rng)
					continue;
				if (un->cloaked && d2 > 20.0f * 20.0f)
					continue;
				float sc = d2;
				if (binfo[b->type].anti_air && unit_is_air(un->type))
					sc *= 0.35f; /* strongly prefer air */
				else if (!binfo[b->type].anti_air && unit_is_air(un->type))
					sc *= 1.35f; /* ground towers slightly prefer ground */
				if (sc < best_sc) {
					best_sc = sc;
					best_u = u;
				}
			}
			if (best_u >= 0) {
				const struct unit *tu = &gs.units[best_u];
				b->turret_yaw = atan2f(tu->x - b->x, tu->z - b->z);
				combat_heat = 1.0f;
				if (b->cd <= 0.0f) {
					b->cd = binfo[b->type].rof;
					int dmg = binfo[b->type].dmg;
					if (binfo[b->type].anti_air && unit_is_air(tu->type))
						dmg = dmg * 3 / 2;
					if (b->type == BT_SPIRE) {
						cnc_sfx(SFX_LASER);
						spawn_beam(b->x, b->y + 14.2f, b->z, tu->x, tu->y + 1.8f, tu->z, 0.35f, 0xff3860U, 0);
						apply_damage_at(b->team, -1, tu->x, tu->z, dmg, 0, best_u, -1);
					} else if (b->type == BT_COIL) {
						cnc_sfx(SFX_ZAP);
						spawn_beam(b->x, b->y + 13.4f, b->z, tu->x, tu->y + 1.8f, tu->z, 0.30f, 0x68f0ffU, 1);
						apply_damage_at(b->team, -1, tu->x, tu->z, dmg, 1, best_u, -1);
					} else if (b->type == BT_SAM) {
						cnc_sfx(SFX_GUN);
						fire_projectile(b->team, -1, b->x, b->y + 6.5f, b->z, tu->x, tu->y + 1.0f, tu->z,
								dmg, 0, 140.0f, 0.4f, 0x58ff98U);
					} else {
						cnc_sfx(SFX_CANNON);
						fire_projectile(b->team, -1, b->x, b->y + 4.0f, b->z, tu->x, tu->y + 1.5f, tu->z,
								dmg, 0, 95.0f, 1.2f, 0xffdf68U);
					}
				}
			}
		}
	}

	/* 3. Update Autonomous AI Agent Units */
	for (int i = 0; i < MAX_UNITS; i++) {
		struct unit *u = &gs.units[i];
		if (!u->active)
			continue;
		if (u->flash > 0.0f)
			u->flash -= dt;
		if (u->cd > 0.0f)
			u->cd -= dt;
		if (u->reveal_t > 0.0f)
			u->reveal_t -= dt;

		/* Opus Juggernaut Self-Healing CI, Elite Field Regen & Quantized Raider Cloak */
		if (u->rank >= 2 && u->hp < u->max_hp) {
			float rate = (u->type == UT_JUGGERNAUT) ? 14.0f : 10.0f;
			u->hp += (int)(gs.time * rate) - (int)((gs.time - dt) * rate);
			if (u->hp > u->max_hp)
				u->hp = u->max_hp;
		} else if (u->type == UT_JUGGERNAUT && u->hp < u->max_hp * 6 / 10) {
			/* 8 HP/s for each unit, from the match clock (no state shared between units or matches) */
			u->hp += (int)(gs.time * 8.0f) - (int)((gs.time - dt) * 8.0f);
		}
		u->cloaked = (u->type == UT_STEALTH && u->reveal_t <= 0.0f) ? 1 : 0;

		/* Scraper Rig Harvester Autonomous Loop */
		if (u->type == UT_HARVESTER) {
			if (u->order == UORDER_HARVEST || (u->order == UORDER_IDLE && u->cargo < HARV_CAP)) {
				u->order = UORDER_HARVEST;
				if (u->cargo >= HARV_CAP) {
					u->order = UORDER_RETURN;
				} else {
					if (u->harv_gx < 0 || gs.shards[u->harv_gz][u->harv_gx] == 0) {
						int best_x = -1, best_z = -1;
						float best_sc = 1e9f;
						for (int gz = 2; gz < N - 2; gz++) {
							for (int gx = 2; gx < N - 2; gx++) {
								if (gs.shards[gz][gx] == 0)
									continue;
								float dx = (gx + 0.5f) * CELL - u->x;
								float dz = (gz + 0.5f) * CELL - u->z;
								float d = sqrtf(dx * dx + dz * dz);
								if (gs.gems[gz][gx])
									d *= 0.65f; /* prefer Golden Context Gems! */
								if (d < best_sc) {
									best_sc = d;
									best_x = gx, best_z = gz;
								}
							}
						}
						if (best_x >= 0) {
							u->harv_gx = best_x, u->harv_gz = best_z;
							u->goal_x = (best_x + 0.5f) * CELL;
							u->goal_z = (best_z + 0.5f) * CELL;
							u->repath_t = 0.0f;
						} else if (u->cargo > 0) {
							u->order = UORDER_RETURN;
						}
					} else {
						float tx = (u->harv_gx + 0.5f) * CELL, tz = (u->harv_gz + 0.5f) * CELL;
						float dx = tx - u->x, dz = tz - u->z;
						if (dx * dx + dz * dz < 8.5f * 8.5f) {
							u->harv_t += dt;
							if (u->harv_t >= 0.45f) {
								u->harv_t = 0.0f;
								int gem = gs.gems[u->harv_gz][u->harv_gx];
								int take = gs.shards[u->harv_gz][u->harv_gx] < 70 ? gs.shards[u->harv_gz][u->harv_gx] : 70;
								gs.shards[u->harv_gz][u->harv_gx] -= (uint16_t)take;
								u->cargo += take;
								if (gem)
									u->gem_cargo += take;
								spawn_part(tx, u->y + 1.2f, tz, (rndf() - 0.5f) * 4.0f, 4.5f, (rndf() - 0.5f) * 4.0f,
									   0.9f, 0.35f, gem ? 0xffd838U : 0x38f8c8U, 1);
							}
						} else {
							u->goal_x = tx, u->goal_z = tz;
						}
					}
				}
			}
			if (u->order == UORDER_RETURN) {
				int best_r = -1;
				float best_d2 = 1e12f;
				for (int b = 0; b < MAX_BLDGS; b++) {
					if (gs.bldgs[b].active && gs.bldgs[b].team == u->team && gs.bldgs[b].type == BT_REFINERY) {
						float rx = gs.bldgs[b].x, rz = (gs.bldgs[b].gz + 3.4f) * CELL;
						float dx = rx - u->x, dz = rz - u->z;
						if (dx * dx + dz * dz < best_d2) {
							best_d2 = dx * dx + dz * dz;
							best_r = b;
						}
					}
				}
				if (best_r >= 0) {
					float rx = gs.bldgs[best_r].x, rz = (gs.bldgs[best_r].gz + 3.3f) * CELL;
					u->goal_x = rx, u->goal_z = rz;
					if (best_d2 < 11.5f * 11.5f) {
						int val = u->cargo + u->gem_cargo; /* Golden Gems worth 2x! */
						gs.sides[u->team].tokens += (float)val;
						if (gs.sides[u->team].tokens > (float)gs.sides[u->team].max_tokens)
							gs.sides[u->team].tokens = (float)gs.sides[u->team].max_tokens;
						if (u->team == 0)
							cnc_sfx(SFX_CASH);
						u->cargo = 0, u->gem_cargo = 0;
						u->harv_gx = -1;
						u->order = UORDER_HARVEST;
					}
				}
			}
		}

		/* Merge Engineer Capture / Instant Full-Repair */
		if (u->type == UT_ENGINEER && u->order == UORDER_ENTER_B) {
			int bid = u->target_id;
			if (bid < 0 || bid >= MAX_BLDGS || !gs.bldgs[bid].active) {
				u->order = UORDER_IDLE;
			} else {
				struct bldg *tb = &gs.bldgs[bid];
				u->goal_x = tb->x, u->goal_z = tb->z;
				float dx = tb->x - u->x, dz = tb->z - u->z;
				float reach = (binfo[tb->type].size * 0.65f + 1.2f) * CELL;
				if (dx * dx + dz * dz <= reach * reach) {
					if (are_allies(u->team, tb->team)) {
						tb->hp = tb->max_hp;
						set_toast("BUILDING RESTORED TO 100%!");
					} else {
						int old_t = tb->team;
						tb->team = u->team;
						refresh_side_tech(old_t);
						refresh_side_tech(u->team);
						set_toast("GIT MERGE --THEIRS: ENEMY BUILDING CAPTURED!");
						if (u->team == 0)
							campaign_on_capture(old_t);
					}
					cnc_sfx(SFX_BUILD_READY);
					u->active = 0;
					continue;
				}
			}
		}

		/* Combat Targeting & Firing */
		float rng = uinfo[u->type].range;
		if (rng > 1.0f) {
			int tgt_u = -1, tgt_b = -1;
			if (u->order == UORDER_ATTACK_U && u->target_id >= 0 && gs.units[u->target_id].active && are_enemies(u->team, gs.units[u->target_id].team))
				tgt_u = u->target_id;
			else if (u->order == UORDER_ATTACK_B && u->target_id >= 0 && gs.bldgs[u->target_id].active && are_enemies(u->team, gs.bldgs[u->target_id].team))
				tgt_b = u->target_id;
			else if (u->order == UORDER_ATTACK_U || u->order == UORDER_ATTACK_B)
				u->order = UORDER_IDLE;

			/* Auto-acquire nearest foe in sight/range when Idle or Attack-Moving (or turret-tracking while moving!) */
			if (tgt_u < 0 && tgt_b < 0) {
				float scan = (u->order == UORDER_AMOVE || u->order == UORDER_IDLE) ? (rng + 18.0f) : rng;
				float best_d2 = scan * scan;
				for (int j = 0; j < MAX_UNITS; j++) {
					if (!gs.units[j].active || !are_enemies(u->team, gs.units[j].team))
						continue;
					float dx = gs.units[j].x - u->x, dz = gs.units[j].z - u->z;
					float d2 = dx * dx + dz * dz;
					if (gs.units[j].cloaked && d2 > 18.0f * 18.0f)
						continue;
					if (d2 < best_d2) {
						best_d2 = d2;
						tgt_u = j;
					}
				}
				if (tgt_u < 0 && (u->order == UORDER_AMOVE || u->order == UORDER_IDLE)) {
					for (int b = 0; b < MAX_BLDGS; b++) {
						if (!gs.bldgs[b].active || !are_enemies(u->team, gs.bldgs[b].team))
							continue;
						float dx = gs.bldgs[b].x - u->x, dz = gs.bldgs[b].z - u->z;
						float d2 = dx * dx + dz * dz;
						if (d2 < best_d2) {
							best_d2 = d2;
							tgt_b = b;
						}
					}
				}
			}

			if (tgt_u >= 0 || tgt_b >= 0) {
				float tx = tgt_u >= 0 ? gs.units[tgt_u].x : gs.bldgs[tgt_b].x;
				float ty = tgt_u >= 0 ? gs.units[tgt_u].y + 1.5f : gs.bldgs[tgt_b].y + 3.0f;
				float tz = tgt_u >= 0 ? gs.units[tgt_u].z : gs.bldgs[tgt_b].z;
				float dx = tx - u->x, dz = tz - u->z;
				float d = sqrtf(dx * dx + dz * dz);
				u->turret_yaw = atan2f(dx, dz);
				if (d <= rng) {
					combat_heat = 1.0f;
					if (u->order == UORDER_ATTACK_U || u->order == UORDER_ATTACK_B) {
						u->goal_x = u->x, u->goal_z = u->z;
					}
					if (!uinfo[u->type].turret_mesh)
						u->yaw = u->turret_yaw;
					if (u->cd <= 0.0f) {
						float rof_mul = u->rank >= 2 ? 0.72f : u->rank == 1 ? 0.85f : 1.0f;
						int shot_dmg = uinfo[u->type].dmg;
						if (u->rank >= 2)
							shot_dmg = shot_dmg * 29 / 20;
						else if (u->rank == 1)
							shot_dmg = shot_dmg * 6 / 5;
						int shot_spl = uinfo[u->type].splash;
						if (u->rank >= 2 && shot_spl == 0 && uinfo[u->type].from_foundry)
							shot_spl = 1;
						u->cd = uinfo[u->type].rof * rof_mul;
						u->reveal_t = 2.2f; /* uncloak on firing */
						uint32_t pcol = u->rank >= 2 ? 0xffe858U :
								u->type == UT_STEALTH ? 0xff4868U :
								u->type == UT_ORBITER ? 0x68ffe0U :
								u->type == UT_BOT || u->type == UT_BUGGY ? 0x58f8ffU : 0xffdf68U;
						float arc = u->type == UT_ARTY ? 16.0f : u->type == UT_SAPPER ? 3.5f : 1.0f;
						float pspd = u->type == UT_ARTY ? 54.0f : u->type == UT_ORBITER ? 110.0f : 92.0f;
						cnc_sfx(u->type == UT_BOT || u->type == UT_BUGGY || u->type == UT_ORBITER ? SFX_GUN : SFX_CANNON);
						fire_projectile(u->team, i, u->x + sinf(u->turret_yaw) * 2.5f, u->y + 2.2f,
								u->z + cosf(u->turret_yaw) * 2.5f, tx, ty, tz,
								shot_dmg, shot_spl, pspd, arc, pcol);
					}
					if (u->order == UORDER_AMOVE || u->order == UORDER_ATTACK_U || u->order == UORDER_ATTACK_B)
						continue; /* hold firing position while in range! */
				} else if (u->order == UORDER_ATTACK_U || u->order == UORDER_ATTACK_B) {
					u->goal_x = tx, u->goal_z = tz;
				}
			} else {
				u->turret_yaw = u->yaw;
			}
		}

		/* Steering & Waypoint Movement + Unit Separation */
		float gdx = u->goal_x - u->x, gdz = u->goal_z - u->z;
		float gd2 = gdx * gdx + gdz * gdz;
		if (gd2 > 2.2f * 2.2f) {
			u->repath_t -= dt;
			float wdx = u->wp_x - u->x, wdz = u->wp_z - u->z;
			if (u->repath_t <= 0.0f || wdx * wdx + wdz * wdz < 3.0f * 3.0f) {
				compute_waypoint(u);
				u->repath_t = 0.65f + (i & 7) * 0.06f;
				wdx = u->wp_x - u->x;
				wdz = u->wp_z - u->z;
			}
			float wd = sqrtf(wdx * wdx + wdz * wdz);
			if (wd > 0.2f) {
				float tyaw = atan2f(wdx, wdz);
				float diff = tyaw - u->yaw;
				while (diff > PI) diff -= TAU;
				while (diff < -PI) diff += TAU;
				u->yaw += diff * (dt * 7.5f > 1.0f ? 1.0f : dt * 7.5f);
				float spd = uinfo[u->type].speed * (u->rank >= 2 ? 1.16f : u->rank == 1 ? 1.08f : 1.0f);
				if (gs.sides[u->team].faction == FACTION_SYNDICATE && !uinfo[u->type].from_foundry)
					spd *= 1.12f;
				float nx = u->x + (wdx / wd) * spd * dt;
				float nz = u->z + (wdz / wd) * spd * dt;
				if (unit_is_air(u->type)) {
					int N = gs.map_n;
					float minw = 4.0f * CELL, maxw = (N - 4) * CELL;
					if (nx < minw) nx = minw;
					if (nx > maxw) nx = maxw;
					if (nz < minw) nz = minw;
					if (nz > maxw) nz = maxw;
					u->x = nx, u->z = nz;
				} else if (tile_passable_for(u->team, (int)(nx / CELL), (int)(nz / CELL))) {
					u->x = nx, u->z = nz;
				} else if (tile_passable_for(u->team, (int)(nx / CELL), (int)(u->z / CELL))) {
					u->x = nx;
				} else if (tile_passable_for(u->team, (int)(u->x / CELL), (int)(nz / CELL))) {
					u->z = nz;
				}
			}
		} else if (u->order == UORDER_MOVE || u->order == UORDER_AMOVE) {
			u->order = UORDER_IDLE;
		}

		/* Soft separation push between friendly/nearby units + heavy tank crush! */
		int u_air = unit_is_air(u->type);
		for (int j = i + 1; j < MAX_UNITS; j++) {
			struct unit *o = &gs.units[j];
			if (!o->active)
				continue;
			int o_air = unit_is_air(o->type);
			if (u_air != o_air)
				continue; /* air and ground don't collide */
			float dx = o->x - u->x, dz = o->z - u->z;
			float min_d = uinfo[u->type].rad + uinfo[o->type].rad;
			float d2 = dx * dx + dz * dz;
			if (d2 < min_d * min_d && d2 > 1e-4f) {
				/* Heavy tracked vehicles crush enemy infantry bots on contact */
				if (!u_air && are_enemies(u->team, o->team)) {
					if (uinfo[u->type].from_foundry && !uinfo[o->type].from_foundry && u->type != UT_BUGGY) {
						award_unit_xp(i, 35);
						o->hp = 0, o->active = 0;
						spawn_explosion(o->x, o->y, o->z, 0.5f, 0);
						continue;
					}
					if (uinfo[o->type].from_foundry && !uinfo[u->type].from_foundry && o->type != UT_BUGGY) {
						award_unit_xp(j, 35);
						u->hp = 0, u->active = 0;
						spawn_explosion(u->x, u->y, u->z, 0.5f, 0);
						break;
					}
				}
				float d = sqrtf(d2);
				float push = (min_d - d) * 0.35f;
				float px = (dx / d) * push, pz = (dz / d) * push;
				if (u_air || tile_passable_for(u->team, (int)((u->x - px) / CELL), (int)((u->z - pz) / CELL))) {
					u->x -= px, u->z -= pz;
				}
				if (o_air || tile_passable_for(o->team, (int)((o->x + px) / CELL), (int)((o->z + pz) / CELL))) {
					o->x += px, o->z += pz;
				}
			}
		}
		u->y = terrain_y(u->x, u->z) + (u_air ? 11.5f : 0.0f);
	}
	snd.combat = snd.combat * 0.96f + combat_heat * 0.04f;

	/* 4. Update Projectiles, Beams & Particles */
	for (int i = 0; i < MAX_PROJS; i++) {
		struct proj *p = &gs.projs[i];
		if (!p->active)
			continue;
		p->prog += (p->spd * dt) / p->dist;
		if (p->prog >= 1.0f) {
			p->active = 0;
			/* Check unit or building hit near impact point */
			int hit_u = -1, hit_b = -1;
			float best_d2 = 5.2f * 5.2f;
			for (int u = 0; u < MAX_UNITS; u++) {
				if (!gs.units[u].active || !are_enemies(p->team, gs.units[u].team))
					continue;
				float dx = gs.units[u].x - p->tx, dz = gs.units[u].z - p->tz;
				if (dx * dx + dz * dz < best_d2) {
					best_d2 = dx * dx + dz * dz;
					hit_u = u;
				}
			}
			if (hit_u < 0) {
				int gx = (int)(p->tx / CELL), gz = (int)(p->tz / CELL);
				if (gx >= 0 && gx < N && gz >= 0 && gz < N && gs.bldg_occ[gz][gx] >= 0) {
					int bid = gs.bldg_occ[gz][gx];
					if (gs.bldgs[bid].active && are_enemies(p->team, gs.bldgs[bid].team))
						hit_b = bid;
				}
			}
			apply_damage_at(p->team, p->src_uid, p->tx, p->tz, p->dmg, p->splash, hit_u, hit_b);
			spawn_explosion(p->tx, p->ty, p->tz, p->splash ? 0.9f : 0.45f, p->splash >= 2);
		} else if (p->arc > 2.0f && (rnd() & 3) == 0) {
			float cx = p->x + (p->tx - p->x) * p->prog;
			float cz = p->z + (p->tz - p->z) * p->prog;
			float cy = p->y + (p->ty - p->y) * p->prog + sinf(p->prog * PI) * p->arc;
			spawn_part(cx, cy, cz, 0, 1.2f, 0, 0.9f, 0.3f, 0x9098a4U, 0);
		}
	}
	for (int i = 0; i < MAX_BEAMS; i++) {
		if (gs.beams[i].active) {
			gs.beams[i].life -= dt;
			if (gs.beams[i].life <= 0.0f)
				gs.beams[i].active = 0;
		}
	}
	for (int i = 0; i < MAX_PARTS; i++) {
		struct part *pt = &gs.parts[i];
		if (!pt->active)
			continue;
		pt->x += pt->vx * dt;
		pt->y += pt->vy * dt;
		pt->z += pt->vz * dt;
		pt->life -= dt;
		if (pt->life <= 0.0f)
			pt->active = 0;
	}

	/* 5. Update Fog of War & Check Victory / Defeat across 2..4 Teams (FFA & 2v2!) */
	update_fow(0);
	if (!gs.briefing_open)
		campaign_tick_objectives(dt);
	{
		int cnt[MAX_TEAMS] = {0, 0, 0, 0};
		for (int i = 0; i < MAX_BLDGS; i++)
			if (gs.bldgs[i].active && !bldg_is_fort(gs.bldgs[i].type) && gs.bldgs[i].team < MAX_TEAMS)
				cnt[gs.bldgs[i].team]++;
		for (int i = 0; i < MAX_UNITS; i++)
			if (gs.units[i].active && gs.units[i].team < MAX_TEAMS)
				cnt[gs.units[i].team]++;
		for (int t = 0; t < gs.num_teams; t++) {
			if (!gs.sides[t].eliminated && cnt[t] == 0) {
				gs.sides[t].eliminated = 1;
				if (gs.num_teams > 2) {
					char msg[64];
					cnc_fmt(msg, sizeof(msg), "PLAYER %d (%s) ELIMINATED!", t + 1, side_corner_tag(t));
					set_toast(msg);
				}
			}
		}
		if (gs.victory == 0 && !gs.briefing_open) {
			/* Find first surviving team and check if any enemy of it still lives */
			int survivor = -1;
			for (int t = 0; t < gs.num_teams; t++) {
				if (cnt[t] > 0) {
					survivor = t;
					break;
				}
			}
			if (survivor >= 0) {
				int any_foe = 0;
				for (int t = 0; t < gs.num_teams; t++) {
					if (cnt[t] > 0 && are_enemies(survivor, t)) {
						any_foe = 1;
						break;
					}
				}
				if (!any_foe) {
					gs.winner_team = survivor;
					gs.victory = are_allies(0, survivor) ? 1 : -1;
				} else if (!gs.player_ai) {
					int ally_alive = 0;
					for (int t = 0; t < gs.num_teams; t++)
						if (cnt[t] > 0 && are_allies(0, t))
							ally_alive = 1;
					if (!ally_alive) {
						gs.winner_team = survivor;
						gs.victory = -1;
					}
				}
			}
		}
		if (prev_victory == 0 && gs.victory > 0)
			campaign_on_victory();
	}
}

#endif
