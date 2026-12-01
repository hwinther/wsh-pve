/*
 * Commit Wars Operations Campaign: two 4-mission arcs (Frontier / Syndicate),
 * briefings, alternate objectives, and staged force layouts on existing maps.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_CAMPAIGN_H
#define WSH_CNC_CAMPAIGN_H

enum {
	CAMP_OBJ_WIPE = 0,       /* annihilate all enemy forces */
	CAMP_OBJ_HUBS = 1,       /* destroy every enemy Main Hub */
	CAMP_OBJ_SURVIVE = 2,    /* hold out for obj_arg seconds */
	CAMP_OBJ_CAPTURE = 3,    /* capture obj_arg enemy structures */
	CAMP_OBJ_KILL_TYPE = 4   /* destroy all enemy buildings of type obj_arg */
};

enum { CAMP_FRONTIER = 0, CAMP_SYNDICATE = 1, CAMP_COUNT = 2 };
#define CAMP_MISSIONS 4

enum {
	CAMP_LAYOUT_STD = 0,
	CAMP_LAYOUT_TUTORIAL = 1,
	CAMP_LAYOUT_HOLDOUT = 2,
	CAMP_LAYOUT_CAPTURE = 3,
	CAMP_LAYOUT_AIRWAR = 4,
	CAMP_LAYOUT_LABS = 5
};

struct camp_mission {
	const char *code, *title, *brief1, *brief2, *brief3;
	int map_id, map_n, ai_diff, obj, obj_arg, layout;
	uint32_t seed;
	float player_tokens, enemy_tokens;
	uint32_t bmask, umask; /* 0 = unrestricted */
};

/* Highest playable mission index+1 per arc (starts at 1 = mission 0 unlocked). */
static int camp_progress[CAMP_COUNT] = {1, 1};

#define CAMP_B(bt) (1u << (bt))
#define CAMP_U(ut) (1u << (ut))

static const uint32_t CAMP_EARLY_B =
	CAMP_B(BT_RACK) | CAMP_B(BT_REFINERY) | CAMP_B(BT_SILO) | CAMP_B(BT_CLI) |
	CAMP_B(BT_WALL) | CAMP_B(BT_GATE) | CAMP_B(BT_TURRET);
static const uint32_t CAMP_EARLY_U =
	CAMP_U(UT_BOT) | CAMP_U(UT_SAPPER) | CAMP_U(UT_ENGINEER) | CAMP_U(UT_HARVESTER) |
	CAMP_U(UT_BUGGY) | CAMP_U(UT_TANK);
static const uint32_t CAMP_MID_B =
	CAMP_EARLY_B | CAMP_B(BT_FOUNDRY) | CAMP_B(BT_RADAR) | CAMP_B(BT_SPIRE) | CAMP_B(BT_COIL) | CAMP_B(BT_SAM);
static const uint32_t CAMP_MID_U =
	CAMP_EARLY_U | CAMP_U(UT_ARTY) | CAMP_U(UT_ORBITER) | CAMP_U(UT_INIT_RIG);
static const uint32_t CAMP_FULL_B = 0;
static const uint32_t CAMP_FULL_U = 0;

static const struct camp_mission camp_missions[CAMP_COUNT][CAMP_MISSIONS] = {
	{ /* Frontier Collective Operations */
		{"F1", "HELLO WORLD",
		 "PROTECT THE INIT RIG AND DEPLOY IT (SELECT + D).",
		 "RAISE A GPU RACK, THEN A PROMPT CLI.",
		 "CLEAR ALL SYNDICATE FORCES FROM SILICON CROSSING.",
		 1, 128, 0, CAMP_OBJ_WIPE, 0, CAMP_LAYOUT_TUTORIAL, 0x46524f31U, 2200.0f, 900.0f,
		 CAMP_EARLY_B, CAMP_EARLY_U},
		{"F2", "TOKEN RUSH",
		 "ESTABLISH TOKEN REFINERY ECONOMY ON DARK FIBER.",
		 "OBJECTIVE: RAZE EVERY ENEMY MAIN BRANCH HUB.",
		 "AUXILIARY STRUCTURES MAY REMAIN IF THE HUB FALLS.",
		 2, 128, 1, CAMP_OBJ_HUBS, 0, CAMP_LAYOUT_STD, 0x46524f32U, 2800.0f, 2400.0f,
		 CAMP_MID_B, CAMP_MID_U},
		{"F3", "HOLD THE BRANCH",
		 "SYNDICATE WAVES WILL PRESS YOUR SW CORNER.",
		 "SURVIVE FOR 3:00 - WIPING THEM EARLY ALSO WINS.",
		 "FORTIFY WITH GUARDRAILS BEFORE THE TIMER EXPIRES.",
		 3, 128, 1, CAMP_OBJ_SURVIVE, 180, CAMP_LAYOUT_HOLDOUT, 0x46524f33U, 3600.0f, 3200.0f,
		 CAMP_MID_B, CAMP_MID_U},
		{"F4", "AIRGAP PROTOCOL",
		 "ENEMY ORBITERS RAID FROM THE NORTHEAST.",
		 "RAISE PACKET FILTER SAMS AND PUSH TO TOTAL WIPE.",
		 "FULL TECH TREE AUTHORIZED - INCLUDING TIER-3.",
		 5, 128, 2, CAMP_OBJ_WIPE, 0, CAMP_LAYOUT_AIRWAR, 0x46524f34U, 4200.0f, 4000.0f,
		 CAMP_FULL_B, CAMP_FULL_U},
	},
	{ /* Open Weights Syndicate Operations */
		{"S1", "FORK BOMB",
		 "DEPLOY THE INIT RIG, THEN BOOTSTRAP A CLI.",
		 "SYNDICATE DOCTRINE: FAST LIGHT AGENTS FIRST.",
		 "ERASE THE FRONTIER OUTPOST ON SILICON CROSSING.",
		 1, 128, 0, CAMP_OBJ_WIPE, 0, CAMP_LAYOUT_TUTORIAL, 0x53594e31U, 2200.0f, 900.0f,
		 CAMP_EARLY_B, CAMP_EARLY_U},
		{"S2", "HOTFIX RAID",
		 "ENGINEERS ARE YOUR PRIMARY WEAPON THIS OP.",
		 "CAPTURE 2 ENEMY STRUCTURES VIA GIT MERGE --THEIRS.",
		 "OR BURN THE BASE - EITHER PATH CLOSES THE TICKET.",
		 2, 128, 1, CAMP_OBJ_CAPTURE, 2, CAMP_LAYOUT_CAPTURE, 0x53594e32U, 2600.0f, 2000.0f,
		 CAMP_EARLY_B | CAMP_B(BT_FOUNDRY), CAMP_EARLY_U},
		{"S3", "WEIGHT POISON",
		 "LOCATE AND DESTROY ALL ENEMY WEIGHT LABS.",
		 "WITHOUT THE LAB THEIR SUPERWEAPON STAYS COLD.",
		 "IGNORE PERIPHERAL HARDENING IF TIME IS TIGHT.",
		 4, 128, 1, CAMP_OBJ_KILL_TYPE, BT_LAB, CAMP_LAYOUT_LABS, 0x53594e33U, 3400.0f, 3000.0f,
		 CAMP_MID_B | CAMP_B(BT_LAB), CAMP_MID_U | CAMP_U(UT_STEALTH) | CAMP_U(UT_JUGGERNAUT)},
		{"S4", "KILL -9 FINALE",
		 "FULL FRONTIER ARMY WITH AIR COVER AWAITS.",
		 "FIELD QUANTIZED RAIDERS AND OVERCLOCK COILS.",
		 "LEAVE NO PROCESS RUNNING - TOTAL WIPE REQUIRED.",
		 5, 128, 2, CAMP_OBJ_WIPE, 0, CAMP_LAYOUT_AIRWAR, 0x53594e34U, 4200.0f, 4000.0f,
		 CAMP_FULL_B, CAMP_FULL_U},
	}
};

static void camp_clear_forces(void)
{
	int N = gs.map_n;
	for (int z = 0; z < N; z++)
		for (int x = 0; x < N; x++)
			gs.bldg_occ[z][x] = -1;
	memset(gs.bldgs, 0, sizeof(gs.bldgs));
	memset(gs.units, 0, sizeof(gs.units));
	for (int t = 0; t < gs.num_teams; t++)
		if (gs.sides[t].active)
			refresh_side_tech(t);
}

static void camp_place_std_bases(void)
{
	for (int t = 0; t < gs.num_teams; t++)
		spawn_corner_base(t, gs.map_n);
}

static void camp_layout_tutorial(int player_fac)
{
	int N = gs.map_n;
	(void)player_fac;
	/* Player: Init Rig + light escort at SW — learn deploy */
	spawn_unit(0, UT_INIT_RIG, 18.0f * CELL, (float)(N - 18) * CELL);
	spawn_unit(0, UT_BOT, 16.5f * CELL, (float)(N - 16) * CELL);
	spawn_unit(0, UT_BOT, 19.5f * CELL, (float)(N - 16) * CELL);
	spawn_unit(0, UT_SAPPER, 17.5f * CELL, (float)(N - 15) * CELL);
	spawn_unit(0, UT_ENGINEER, 20.0f * CELL, (float)(N - 17) * CELL);
	/* Enemy: small NE firebase */
	place_building(1, BT_HUB, N - 20, 14, 0);
	place_building(1, BT_RACK, N - 15, 14, 0);
	place_building(1, BT_CLI, N - 18, 18, 0);
	spawn_unit(1, UT_BOT, (float)(N - 16) * CELL, 20.0f * CELL);
	spawn_unit(1, UT_BOT, (float)(N - 14) * CELL, 19.0f * CELL);
	spawn_unit(1, UT_SAPPER, (float)(N - 17) * CELL, 21.0f * CELL);
	spawn_unit(1, UT_BUGGY, (float)(N - 15) * CELL, 22.5f * CELL);
}

static void camp_layout_holdout(void)
{
	int N = gs.map_n;
	camp_place_std_bases();
	/* Extra SW turrets + armor for the timed defense */
	place_building(0, BT_TURRET, 22, N - 18, 0);
	place_building(0, BT_TURRET, 24, N - 22, 0);
	place_building(0, BT_TURRET, 18, N - 24, 0);
	spawn_unit(0, UT_TANK, 23.0f * CELL, (float)(N - 16) * CELL);
	spawn_unit(0, UT_TANK, 25.0f * CELL, (float)(N - 18) * CELL);
	spawn_unit(0, UT_SAPPER, 21.0f * CELL, (float)(N - 15) * CELL);
	/* Seed a nearby enemy probe so pressure starts sooner */
	spawn_unit(1, UT_BUGGY, (float)(N / 2) * CELL, (float)(N / 2 + 8) * CELL);
	spawn_unit(1, UT_TANK, (float)(N / 2 + 4) * CELL, (float)(N / 2 + 6) * CELL);
	spawn_unit(1, UT_SAPPER, (float)(N / 2 - 3) * CELL, (float)(N / 2 + 10) * CELL);
	gs.sides[1].ai_wave_t = 18.0f;
}

static void camp_layout_capture(void)
{
	int N = gs.map_n;
	place_building(0, BT_HUB, 14, N - 20, 0);
	place_building(0, BT_RACK, 10, N - 20, 0);
	place_building(0, BT_CLI, 14, N - 15, 0);
	spawn_unit(0, UT_ENGINEER, 18.0f * CELL, (float)(N - 16) * CELL);
	spawn_unit(0, UT_ENGINEER, 19.5f * CELL, (float)(N - 17) * CELL);
	spawn_unit(0, UT_ENGINEER, 17.0f * CELL, (float)(N - 15) * CELL);
	spawn_unit(0, UT_BOT, 20.0f * CELL, (float)(N - 14) * CELL);
	spawn_unit(0, UT_BOT, 21.5f * CELL, (float)(N - 16) * CELL);
	spawn_unit(0, UT_BUGGY, 22.0f * CELL, (float)(N - 18) * CELL);
	/* Soft NE base rich in capturable structures */
	place_building(1, BT_HUB, N - 20, 14, 0);
	place_building(1, BT_RACK, N - 15, 14, 0);
	place_building(1, BT_CLI, N - 18, 18, 0);
	place_building(1, BT_REFINERY, N - 24, 14, 1);
	place_building(1, BT_TURRET, N - 16, 20, 0);
	spawn_unit(1, UT_BOT, (float)(N - 14) * CELL, 22.0f * CELL);
	spawn_unit(1, UT_SAPPER, (float)(N - 17) * CELL, 21.0f * CELL);
}

static void camp_layout_airwar(void)
{
	int N = gs.map_n;
	camp_place_std_bases();
	place_building(0, BT_RADAR, 10, N - 15, 0);
	place_building(0, BT_SAM, 22, N - 18, 0);
	place_building(0, BT_SAM, 20, N - 24, 0);
	place_building(1, BT_RADAR, N - 15, 10, 0);
	place_building(1, BT_FOUNDRY, N - 24, 14, 0); /* clear of the 3x3 hub at N - 20 */
	spawn_unit(1, UT_ORBITER, (float)(N - 18) * CELL, 26.0f * CELL);
	spawn_unit(1, UT_ORBITER, (float)(N - 14) * CELL, 28.0f * CELL);
	spawn_unit(1, UT_ORBITER, (float)(N - 20) * CELL, 30.0f * CELL);
	spawn_unit(0, UT_ORBITER, 26.0f * CELL, (float)(N - 22) * CELL);
	gs.sides[1].ai_wave_t = 12.0f;
}

static void camp_layout_labs(void)
{
	int N = gs.map_n;
	camp_place_std_bases();
	/* The objective needs a lab from the start; the second rack powers it */
	place_building(1, BT_RACK, N - 11, 14, 0);
	place_building(1, BT_FOUNDRY, N - 24, 14, 0);
	place_building(1, BT_RADAR, N - 15, 10, 0);
	place_building(1, BT_LAB, N - 20, 10, 0);
}

static const char *camp_obj_label(int obj, int arg)
{
	static char buf[48];
	switch (obj) {
	case CAMP_OBJ_HUBS: return "DESTROY ENEMY MAIN HUBS";
	case CAMP_OBJ_SURVIVE:
		cnc_fmt(buf, sizeof(buf), "SURVIVE %d:%02d", arg / 60, arg % 60);
		return buf;
	case CAMP_OBJ_CAPTURE:
		cnc_fmt(buf, sizeof(buf), "CAPTURE %d ENEMY STRUCTURES", arg);
		return buf;
	case CAMP_OBJ_KILL_TYPE:
		cnc_fmt(buf, sizeof(buf), "DESTROY ALL ENEMY %s", binfo[arg].short_name);
		return buf;
	default: return "DESTROY ALL ENEMY FORCES";
	}
}

static void camp_open_briefing(const struct camp_mission *m)
{
	gs.briefing_open = 1;
	str_copy(gs.brief_title, m->title, sizeof(gs.brief_title));
	str_copy(gs.brief_l1, m->brief1, sizeof(gs.brief_l1));
	str_copy(gs.brief_l2, m->brief2, sizeof(gs.brief_l2));
	str_copy(gs.brief_l3, m->brief3, sizeof(gs.brief_l3));
	set_toast(camp_obj_label(m->obj, m->obj_arg));
}

/* Bootstrap a campaign mission over a freshly initialized 1v1 map. */
static void campaign_begin(int side, int mission_idx)
{
	if (side < 0 || side >= CAMP_COUNT || mission_idx < 0 || mission_idx >= CAMP_MISSIONS)
		return;
	const struct camp_mission *m = &camp_missions[side][mission_idx];
	int fac = (side == CAMP_FRONTIER) ? FACTION_FRONTIER : FACTION_SYNDICATE;

	sim_init_match_ex(fac, m->ai_diff, m->map_id, m->map_n, 2, TEAM_MODE_FFA, m->seed, 0);

	gs.camp_active = 1;
	gs.camp_side = side;
	gs.camp_mission = mission_idx;
	gs.camp_obj = m->obj;
	gs.camp_obj_arg = m->obj_arg;
	gs.camp_obj_count = 0;
	gs.camp_survive_left = (m->obj == CAMP_OBJ_SURVIVE) ? (float)m->obj_arg : 0.0f;
	gs.camp_bmask = m->bmask;
	gs.camp_umask = m->umask;

	camp_clear_forces();
	switch (m->layout) {
	case CAMP_LAYOUT_TUTORIAL: camp_layout_tutorial(fac); break;
	case CAMP_LAYOUT_HOLDOUT: camp_layout_holdout(); break;
	case CAMP_LAYOUT_CAPTURE: camp_layout_capture(); break;
	case CAMP_LAYOUT_AIRWAR: camp_layout_airwar(); break;
	case CAMP_LAYOUT_LABS: camp_layout_labs(); break;
	default: camp_place_std_bases(); break;
	}

	gs.sides[0].tokens = m->player_tokens;
	gs.sides[0].disp_tokens = (int)m->player_tokens;
	gs.sides[0].faction = fac;
	gs.sides[0].ai_difficulty = 1;
	gs.sides[1].tokens = m->enemy_tokens;
	gs.sides[1].disp_tokens = (int)m->enemy_tokens;
	gs.sides[1].faction = (fac == FACTION_FRONTIER) ? FACTION_SYNDICATE : FACTION_FRONTIER;
	gs.sides[1].ai_difficulty = m->ai_diff;
	refresh_side_tech(0);
	refresh_side_tech(1);
	update_fow(0);
	camp_open_briefing(m);
}

static void campaign_on_capture(int from_team)
{
	if (!gs.camp_active || gs.camp_obj != CAMP_OBJ_CAPTURE || gs.victory != 0)
		return;
	if (from_team == 0)
		return;
	gs.camp_obj_count++;
	{
		char msg[64];
		cnc_fmt(msg, sizeof(msg), "STRUCTURE CAPTURED %d/%d", gs.camp_obj_count, gs.camp_obj_arg);
		set_toast(msg);
	}
	if (gs.camp_obj_count >= gs.camp_obj_arg) {
		gs.victory = 1;
		gs.winner_team = 0;
	}
}

static void campaign_tick_objectives(float dt)
{
	if (!gs.camp_active || gs.victory != 0 || gs.player_ai)
		return;

	if (gs.camp_obj == CAMP_OBJ_SURVIVE && gs.camp_survive_left > 0.0f) {
		gs.camp_survive_left -= dt;
		if (gs.camp_survive_left <= 0.0f) {
			gs.camp_survive_left = 0.0f;
			gs.victory = 1;
			gs.winner_team = 0;
			set_toast("HOLD COMPLETE - BRANCH SECURED!");
			return;
		}
	}

	if (gs.camp_obj == CAMP_OBJ_HUBS) {
		int hubs = 0;
		for (int i = 0; i < MAX_BLDGS; i++)
			if (gs.bldgs[i].active && gs.bldgs[i].team != 0 && gs.bldgs[i].type == BT_HUB)
				hubs++;
		if (hubs == 0) {
			gs.victory = 1;
			gs.winner_team = 0;
			set_toast("ENEMY MAIN HUBS ONLINE OFFLINE!");
		}
	} else if (gs.camp_obj == CAMP_OBJ_KILL_TYPE) {
		int left = 0;
		for (int i = 0; i < MAX_BLDGS; i++)
			if (gs.bldgs[i].active && gs.bldgs[i].team != 0 && gs.bldgs[i].type == gs.camp_obj_arg)
				left++;
		if (left == 0) {
			gs.victory = 1;
			gs.winner_team = 0;
			set_toast("TARGET STRUCTURES ELIMINATED!");
		}
	}
}

static void campaign_on_victory(void)
{
	if (!gs.camp_active || gs.victory <= 0)
		return;
	int next = gs.camp_mission + 2; /* progress is exclusive upper bound of unlocked index+1 */
	if (next > CAMP_MISSIONS)
		next = CAMP_MISSIONS;
	if (camp_progress[gs.camp_side] < next)
		camp_progress[gs.camp_side] = next;
}

static int camp_mission_unlocked(int side, int mission_idx)
{
	if (side < 0 || side >= CAMP_COUNT || mission_idx < 0 || mission_idx >= CAMP_MISSIONS)
		return 0;
	return mission_idx < camp_progress[side];
}

#endif
