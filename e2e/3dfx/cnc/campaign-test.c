/*
 * A host test of wshcnc's campaign (campaign.h, sim.h), with the C library and without 3D or sound:
 * wins and loses missions in the simulation and checks what that unlocks.
 *
 *   cc -O2 -std=gnu99 -I../../wisp -o campaign-test campaign-test.c -lm && ./campaign-test
 *
 * For every objective type (wipe, hubs, survive, capture, target type) it starts a mission that has
 * it, checks that nothing is won while the objective is open, meets the objective, and checks that
 * the mission is won and the next one unlocked. Then, for each, that the victory handler does not run
 * a second time while the won battle goes on. The same for the missions with another objective won
 * by wiping out the enemy, for a defeat (nothing unlocked), for the last mission of an arc (the
 * progress stays in range), and for a skirmish (no campaign progress).
 * Prints ok and FAIL lines, then PASS or FAIL; exit 0 on PASS.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#include <stdio.h>

/* the whole program in one unit: the simulation is static in cnc.c */
#include "cnc.c"

uint32_t plat_us(void) { return 0; }
int plat_key(void) { return 0; }
void plat_poll_input(struct plat_input *in) { memset(in, 0, sizeof(*in)); }
void plat_out(const char *line) { puts(line); }
void plat_sleep(int ms) { (void)ms; }
int plat_wrapper_rev(char *buf, int n) { (void)buf, (void)n; return 0; }
void plat_audio_init(int enable) { (void)enable; }
void plat_audio_tick(void) {}
void plat_audio_close(void) {}

#define DT (1.0f / 30.0f)

static int fails;
static void check(int ok, const char *mission, const char *what)
{
	printf("%s %s: %s\n", ok ? "ok  " : "FAIL", mission, what);
	fails += !ok;
}

/* The mission from a fresh start of its arc: only the missions up to it are unlocked */
static void begin(int side, int mission)
{
	camp_progress[side] = mission + 1;
	campaign_begin(side, mission);
	gs.briefing_open = 0;
}

static void ticks(int n)
{
	for (int i = 0; i < n; i++)
		sim_tick(DT);
}

/* Everything of a team, or only its buildings of one type */
static void raze(int team, int type)
{
	for (int i = 0; i < MAX_BLDGS; i++)
		if (gs.bldgs[i].active && gs.bldgs[i].team == team && (type < 0 || gs.bldgs[i].type == type))
			destroy_building(i);
	for (int i = 0; type < 0 && i < MAX_UNITS; i++)
		if (gs.units[i].team == team)
			gs.units[i].active = 0;
}

/* An engineer of the player's next to an enemy building, sent into it */
static void capture_one(void)
{
	for (int i = 0; i < MAX_BLDGS; i++) {
		struct bldg *b = &gs.bldgs[i];
		if (!b->active || b->team != 1 || b->type == BT_HUB)
			continue;
		int u = spawn_unit(0, UT_ENGINEER, b->x, b->z);
		if (u >= 0) {
			gs.units[u].order = UORDER_ENTER_B;
			gs.units[u].target_id = i;
		}
		sim_tick(DT);
		return;
	}
}

static void meet_objective(void)
{
	switch (gs.camp_obj) {
	case CAMP_OBJ_HUBS: raze(1, BT_HUB); break;
	case CAMP_OBJ_KILL_TYPE: raze(1, gs.camp_obj_arg); break;
	case CAMP_OBJ_SURVIVE: gs.camp_survive_left = DT * 0.5f; break;
	case CAMP_OBJ_CAPTURE:
		for (int n = gs.camp_obj_arg; n > 0; n--) {
			if (gs.victory != 0)
				break;
			capture_one();
		}
		break;
	default: raze(1, -1); break;
	}
	sim_tick(DT);
}

static void check_won(int side, int mission, const char *code)
{
	int last = mission + 1 >= CAMP_MISSIONS;
	check(gs.victory == 1 && gs.winner_team == 0, code, "won");
	check(camp_progress[side] == (last ? CAMP_MISSIONS : mission + 2), code,
	      last ? "progress stays at the last mission" : "the next mission is unlocked");
	if (!last)
		check(camp_mission_unlocked(side, mission + 1), code, "the Ops Room offers the next mission");
	/* the handler only raises the progress, so taking it back shows a second call */
	camp_progress[side] = 0;
	ticks(90);
	check(camp_progress[side] == 0, code, "the victory handler runs once");
	check(gs.victory == 1, code, "still won 3 s later");
}

int main(void)
{
	static const char *const obj_name[] = {"wipe", "hubs", "survive", "capture", "target type"};
	int seen[5] = {0};
	char name[48];

	for (int side = 0; side < CAMP_COUNT; side++) {
		for (int m = 0; m < CAMP_MISSIONS; m++) {
			const struct camp_mission *cm = &camp_missions[side][m];
			seen[cm->obj] = 1;

			snprintf(name, sizeof(name), "%s by objective (%s)", cm->code, obj_name[cm->obj]);
			begin(side, m);
			ticks(30);
			check(gs.victory == 0 && camp_progress[side] == m + 1, name, "open at the start");
			meet_objective();
			check_won(side, m, name);

			if (cm->obj != CAMP_OBJ_WIPE) {
				snprintf(name, sizeof(name), "%s by elimination", cm->code);
				begin(side, m);
				ticks(30);
				raze(1, -1);
				sim_tick(DT);
				check_won(side, m, name);
			}

			snprintf(name, sizeof(name), "%s defeat", cm->code);
			begin(side, m);
			ticks(30);
			raze(0, -1);
			ticks(90);
			check(gs.victory == -1, name, "lost");
			check(camp_progress[side] == m + 1, name, "nothing unlocked");
		}
	}
	for (int i = 0; i < 5; i++)
		check(seen[i], obj_name[i], "an objective of a mission");

	camp_progress[0] = camp_progress[1] = 1;
	sim_init_match(FACTION_FRONTIER, 1, 1, 0x434e4331U, 0);
	ticks(30);
	raze(1, -1);
	sim_tick(DT);
	check(gs.victory == 1, "skirmish", "won");
	check(camp_progress[0] == 1 && camp_progress[1] == 1, "skirmish", "no campaign progress");

	printf("%s\n", fails ? "FAIL" : "PASS");
	return fails != 0;
}
