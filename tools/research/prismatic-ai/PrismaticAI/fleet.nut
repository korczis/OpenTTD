/*
 * Fleet management, every heartbeat: capacity follows demand instead of a count fixed at build time.
 *
 * - A route is the set of stations in a vehicle's orders. For each route, the cargo waiting at its
 *   stations (AIStation.GetCargoWaiting) is compared with one vehicle's capacity: when more than 1.5
 *   loads wait and money is above the reserve, one more vehicle is cloned with shared orders, up to
 *   a cap per type (road 8, air 4, ships ships_cap). Trains are not added here: a rail line's trains and wagons are
 *   the Rhai steward's targets, which lines.nut ReconcileLines carries out up to the line's
 *   trains_max, the trains its two-platform termini hold without a meeting on the single track.
 * - Too many vehicles: on a two-stop route the game's link graph gives the planned monthly flow
 *   each way (GetCargoPlannedVia); needed = max(1, ceil(flow / one vehicle's monthly capacity)), and
 *   the newest vehicle above that is sold. Without link data yet, a route with more than one vehicle
 *   where under a quarter of a load waits for 6 heartbeats in a row sells its newest.
 * - A vehicle older than two years that lost money last year and this year is sent to its depot
 *   and sold once it stands there.
 * Every action is logged with its station tile, so the camera can show it.
 */

function PrismaticAI::RouteKey(v) {
	local ids = [];
	for (local i = 0; i < AIOrder.GetOrderCount(v); i++) {
		local st = AIStation.GetStationID(AIOrder.GetOrderDestination(v, i));
		if (AIStation.IsValidStation(st)) ids.push(st);
	}
	ids.sort();
	local k = "";
	foreach (s in ids) k += s + ",";
	return k;
}

function PrismaticAI::DepotFor(v) {
	local type = AIVehicle.GetVehicleType(v);
	local first = AIOrder.GetOrderDestination(v, 0);
	if (type == AIVehicle.VT_AIR) return AIAirport.GetHangarOfAirport(first);
	if (type == AIVehicle.VT_WATER) return PrismaticAI.ShipDepotFor(v); /* ships.nut */
	if (type != AIVehicle.VT_ROAD) return -1;
	local depots = AIDepotList(AITile.TRANSPORT_ROAD);
	depots.Valuate(AIMap.DistanceManhattan, first);
	depots.KeepBelowValue(16);
	depots.Sort(AIList.SORT_BY_VALUE, AIList.SORT_ASCENDING);
	return depots.IsEmpty() ? -1 : depots.Begin();
}

/* Whether the route's vehicles that are old enough to judge (a year) earned money last year. Little
 * waiting cargo on such a route means it is served well, not over-served: aircraft pick up every
 * passenger, and the "nothing waits" rule sold a pair of planes earning about 67k a year each, until
 * the air routes were gone (LAN AI battle, research/ai-battle/README.md). */
function PrismaticAI::RouteEarns(k) {
	local profit = 0, judged = 0;
	local all = AIVehicleList();
	for (local u = all.Begin(); !all.IsEnd(); u = all.Next()) {
		if (AIVehicle.GetAge(u) < 365 || PrismaticAI.RouteKey(u) != k) continue;
		profit += AIVehicle.GetProfitLastYear(u);
		judged++;
	}
	return judged == 0 || profit > 0;
}

/* The setting air_add_full: how full, in percent, the planes calling at an airport of ours must fly
 * before one more plane calls there (0: off). Read here, not in Behaviour (main.nut), because the
 * static fleet and pair-search helpers that use it have no `b`.
 *
 * Why (the owner's co-play game, 2026-11-22, seed 20261122, 1979, read from openttd://vehicles):
 * PrismaticAI's 50 planes flew 35 routes between 9 airports, a full mesh with 7-8 routes and 7-13
 * planes at each airport; they flew 56% full over 171 tiles on average, 9 of them stood broken
 * down, and they earned 22.5k a plane. AAAHogEx's 42 planes flew from 22 airports, one route at
 * each, 89% full over 217 tiles, none broken down, and earned 85k a plane, on the same engine
 * (Bakewell Luckett LB-9). The bot added planes by what a route's planes earned on average
 * (InvestSurplus) and by a fixed 20 passengers waiting (air_add_waiting), and new routes from an
 * airport it had (air_reuse, on once rich); each shared the same airport's passengers. A plane
 * where the planes already fly half empty carries nobody new and pays its running cost. In a
 * headless match (OpenTTD seed 31337, 1960-1970, against AAAHogEx and AdmiralAI) the default
 * bot's air profit was 389k a year with 10 planes in 1963 and 250k with 49 planes on 19 routes
 * in 1968. Waiting passengers were tried first as the measure (a full plane load at every
 * airport of the route): it held that bot at 4 planes, because a station's rating keeps fewer
 * passengers waiting than one 200-seat plane takes, and cost 40% of company value. */
function PrismaticAI::AirAddFull() {
	return max(0, AIController.GetSetting("air_add_full"));
}

/* How full, in percent of their passenger capacity, the planes among `vehicles` (vehicle ids as
 * list keys) fly now; -1 when none of them is flying. Only a running plane counts (not one
 * loading at a station, in a hangar or broken down): it holds the load of the leg it flies. */
function PrismaticAI::AirLoadPercent(vehicles) {
	local pax = PrismaticAI.PassengerCargo();
	if (pax == -1) return -1;
	local load = 0, cap = 0;
	foreach (v, _ in vehicles) {
		if (AIVehicle.GetVehicleType(v) != AIVehicle.VT_AIR || AIVehicle.GetState(v) != AIVehicle.VS_RUNNING) continue;
		local c = AIVehicle.GetCapacity(v, pax);
		if (c <= 0) continue;
		cap += c;
		load += AIVehicle.GetCargoLoad(v, pax);
	}
	return cap > 0 ? load * 100 / cap : -1;
}

/* Whether air route `v` (a plane on it) fills one plane more: its flying planes are at least
 * air_add_full percent full (AirAddFull; 0, or no plane of the route flying now: yes). */
function PrismaticAI::AirRouteHasDemand(v) {
	local full = PrismaticAI.AirAddFull();
	if (full == 0) return true;
	local k = PrismaticAI.RouteKey(v);
	local planes = AIList();
	foreach (u, _ in AIVehicleList_Station(AIStation.GetStationID(AIOrder.GetOrderDestination(v, 0)))) {
		if (PrismaticAI.RouteKey(u) == k) planes.AddItem(u, 0);
	}
	local pct = PrismaticAI.AirLoadPercent(planes);
	return pct < 0 || pct >= full;
}

/*
 * Yield gates (settings load_add_min, road_yield, road_probes; info.nut "Yield" block).
 *
 * Why (headless matches of 2026-11-22, the live game's settings, 1950-1956, seeds 15805, 2927,
 * 31337 and 4242 against AAAHogEx, LuDiAI AfterFix, CivilAI and AdmiralAI, referee REF Q lines):
 * - InvestSurplus judged a route by what its year-old vehicles earned on average, so a route
 *   that earned anything above price / invest_ppv_div grew to its cap whether one more vehicle
 *   carried anybody or not. Seed 15805: the first air route earned 109302 a year with 5 planes
 *   (21860 each); InvestSurplus took it to 10 planes, and the 10 earned 118569 (11856 each) while
 *   flying 28-33% full. Seed 2927: 138599 with 6 planes, 100370 with 10. On the road it added
 *   buses to routes earning 892 to 1684 a vehicle, up to 8 on one route.
 * - Bus routes came first: the heartbeat built one a heartbeat up to the autopilot's 30 routes,
 *   18 by 1951 on seed 15805, while the company's 23 to 42 road vehicles earned 7.3k to 13.5k
 *   a year between them, a few hundred each, and the second air route waited until 1954-55 for
 *   money and loan headroom.
 *
 * RouteLoad measures how full a route's vehicles run, leg by leg: every heartbeat it samples the
 * cargo aboard each running vehicle into the directed leg it is on (LegKey: from the stop before
 * its current order to that order's stop), as decaying sums per leg. Cargo does not change during
 * a leg, so a sample is the load the vehicle left the previous stop with. A route reads as full as
 * its busiest leg, once every leg of its orders is judged. RoadPays decides whether another bus
 * route is worth building from what the company's year-old road vehicles earned last year against
 * their price.
 *
 * Why per leg (review of PR #243, item 9; research/mechanisms/prismatic-ai.md "Route load per
 * leg"): the sums were pooled over the whole route, so a one-way route (a freight ship loads full
 * at its producer and sails back empty) read about half full however much cargo piled up, and
 * load_add_min 50 held it. A route none of whose vehicles ran kept its last reading for ever, and
 * the table was not saved, so a save and load changed what the gate decided.
 */

/* Route key (RouteKey) -> {leg (LegKey) -> [load, cap, seen, last]}: per directed leg the decaying
 * sums of the cargo aboard and of the capacity sampled (FoldRouteLoads), the vehicle samples it had
 * (at most ROUTE_LOAD_SEEN_MAX) and the date of the last one. Saved (restore.nut Save). */
ROUTE_LOAD <- {};
/* Each heartbeat every sum loses this part of itself (x - x / 8), sampled or not: about the last 8
 * heartbeats weigh most, and load and capacity shrink alike, so a leg's reading keeps its ratio. */
const ROUTE_LOAD_DECAY = 8;
/* A leg is judged once it had this many vehicle samples ... */
const ROUTE_LOAD_MIN_SAMPLES = 4;
/* ... the last at most this many days ago: a leg no vehicle ran on for half a year says nothing. */
const ROUTE_LOAD_FRESH_DAYS = 180;
/* A route with no vehicle left whose last sample is older than this is forgotten. */
const ROUTE_LOAD_FORGET_DAYS = 360;
/* The sample count stops here (it only has to reach ROUTE_LOAD_MIN_SAMPLES). */
const ROUTE_LOAD_SEEN_MAX = 1000;
/* At most this many routes are kept, and none whose key is longer than ROUTE_LOAD_KEY_MAX
 * characters: Save hands the table to the game, which keeps strings of at most 255. */
const ROUTE_LOAD_MAX_ROUTES = 500;
const ROUTE_LOAD_KEY_MAX = 200;

/* The cargo vehicle `v` carries: its engine's when it has room for it, else (a vehicle refitted at
 * purchase, ships.nut BuildVehicleWithRefit) the one it has the most room for; -1 for none. */
function PrismaticAI::VehicleCargo(v) {
	local c = AIEngine.GetCargoType(AIVehicle.GetEngineType(v));
	if (AIVehicle.GetCapacity(v, c) > 0) return c;
	return PrismaticAI.RestoreCargo(v); /* restore.nut */
}

/* The station ids of vehicle `v`'s go-to-station orders, in order. */
function PrismaticAI::OrderStations(v) {
	local st = [];
	for (local i = 0; i < AIOrder.GetOrderCount(v); i++) {
		if (!AIOrder.IsGotoStationOrder(v, i)) continue;
		local s = AIStation.GetStationID(AIOrder.GetOrderDestination(v, i));
		st.push(AIStation.IsValidStation(s) ? s : -1);
	}
	return st;
}

/* The directed leg into stop `i` of `st` (OrderStations): "<from>><to>", `from` the nearest stop
 * before it, cyclically, at another station; null when there is none or a station is gone. */
function PrismaticAI::LegInto(st, i) {
	local n = st.len();
	if (n < 2 || st[i] == -1) return null;
	for (local j = 1; j < n; j++) {
		local p = st[(i - j + n) % n];
		if (p == st[i]) continue;
		return p == -1 ? null : p + ">" + st[i];
	}
	return null;
}

/* The leg vehicle `v` runs on now (LegInto its current order; `st`: its OrderStations); null when
 * its current order is not a stop of its order list (a depot it was sent to for service or sale). */
function PrismaticAI::LegKey(v, st) {
	if (!AIOrder.IsGotoStationOrder(v, AIOrder.ORDER_CURRENT)) return null;
	local cur = AIOrder.ResolveOrderPosition(v, AIOrder.ORDER_CURRENT);
	if (cur < 0) return null;
	/* The current order's place among the station orders. */
	local k = -1;
	for (local i = 0; i <= cur && i < AIOrder.GetOrderCount(v); i++) if (AIOrder.IsGotoStationOrder(v, i)) k++;
	return (k < 0 || k >= st.len()) ? null : PrismaticAI.LegInto(st, k);
}

/* The pure step of SampleRouteLoads (and of the self-test's made-up heartbeats): `old` (a
 * ROUTE_LOAD table) one heartbeat later, with `samples` taken on `date` added. `samples`: route key
 * -> {legs = {leg -> true} (every leg of the route's orders), seen = {leg -> [load, cap, n]}}. Every
 * sum decays, sampled or not; a route not in `samples` (no vehicle left) whose last sample is older
 * than ROUTE_LOAD_FORGET_DAYS is dropped. Returns a new table and leaves `old` as it is, so a save
 * while the heartbeat is suspended halfway still sees the last whole table. */
function PrismaticAI::FoldRouteLoads(old, samples, date) {
	local next = {};
	foreach (k, legs in old) {
		local keep = {}, recent = false;
		foreach (leg, e in legs) {
			keep[leg] <- [e[0] - e[0] / ROUTE_LOAD_DECAY, e[1] - e[1] / ROUTE_LOAD_DECAY, e[2], e[3]];
			if (e[2] > 0 && date - e[3] <= ROUTE_LOAD_FORGET_DAYS) recent = true;
		}
		if (recent || samples.rawin(k)) next[k] <- keep;
	}
	foreach (k, s in samples) {
		if (k.len() > ROUTE_LOAD_KEY_MAX) continue;
		if (!next.rawin(k)) {
			if (next.len() >= ROUTE_LOAD_MAX_ROUTES) continue;
			next[k] <- {};
		}
		local legs = next[k];
		/* Only the legs its vehicles' orders have now: a leg of orders no vehicle has any more would
		 * go stale and keep the route unjudged for good. */
		local gone = [];
		foreach (leg, _ in legs) if (!s.legs.rawin(leg) && !s.seen.rawin(leg)) gone.push(leg);
		foreach (leg in gone) delete legs[leg];
		foreach (leg, _ in s.legs) if (!legs.rawin(leg)) legs[leg] <- [0, 0, 0, 0];
		foreach (leg, x in s.seen) {
			if (!legs.rawin(leg)) legs[leg] <- [0, 0, 0, 0];
			local e = legs[leg];
			e[0] += x[0];
			e[1] += x[1];
			e[2] = min(ROUTE_LOAD_SEEN_MAX, e[2] + x[2]);
			e[3] = date;
		}
	}
	return next;
}

/* Samples the cargo aboard every running road vehicle, plane and ship of ours into the leg it is on
 * and folds the heartbeat into ROUTE_LOAD. Once a heartbeat (ManageFleet). Breakdowns, loading and
 * depot visits are samples missing, never empty loads. */
function PrismaticAI::SampleRouteLoads() {
	if (!ROUTE_LOAD_TESTED) PrismaticAI.RouteLoadSelfTest();
	local samples = {};
	foreach (v, _ in AIVehicleList()) {
		local type = AIVehicle.GetVehicleType(v);
		if (type != AIVehicle.VT_ROAD && type != AIVehicle.VT_AIR && type != AIVehicle.VT_WATER) continue;
		local k = PrismaticAI.RouteKey(v);
		if (k == "") continue;
		if (!samples.rawin(k)) samples[k] <- {legs = {}, seen = {}};
		/* The route's legs are those of all its vehicles' orders: two vehicles may call at the same
		 * stations in another order (RouteKey is the set of stations). */
		local st = PrismaticAI.OrderStations(v), legs = samples[k].legs;
		for (local i = 0; i < st.len(); i++) {
			local into = PrismaticAI.LegInto(st, i);
			if (into != null) legs[into] <- true;
		}
		if (AIVehicle.GetState(v) != AIVehicle.VS_RUNNING || AIVehicle.IsInDepot(v)) continue;
		local leg = PrismaticAI.LegKey(v, st);
		if (leg == null) continue;
		local cargo = PrismaticAI.VehicleCargo(v);
		local cap = (cargo == -1) ? 0 : AIVehicle.GetCapacity(v, cargo);
		if (cap <= 0) continue;
		local seen = samples[k].seen;
		if (!seen.rawin(leg)) seen[leg] <- [0, 0, 0];
		seen[leg][0] += AIVehicle.GetCargoLoad(v, cargo);
		seen[leg][1] += cap;
		seen[leg][2]++;
	}
	ROUTE_LOAD = PrismaticAI.FoldRouteLoads(ROUTE_LOAD, samples, AIDate.GetCurrentDate());
}

/* How full, in percent, route `k` of `table` (a ROUTE_LOAD table) ran: its busiest leg's decayed
 * load against its decayed capacity, once every leg is judged on `date` (ROUTE_LOAD_MIN_SAMPLES
 * samples, the last within ROUTE_LOAD_FRESH_DAYS); -1 while any is not, so an empty return leg
 * sampled often cannot decide while the loaded leg is still unknown. */
function PrismaticAI::RouteLoadOn(table, k, date) {
	if (!table.rawin(k)) return -1;
	local best = -1;
	foreach (leg, e in table[k]) {
		if (e[2] < ROUTE_LOAD_MIN_SAMPLES || date - e[3] > ROUTE_LOAD_FRESH_DAYS || e[1] <= 0) return -1;
		best = max(best, e[0] * 100 / e[1]);
	}
	return best;
}

/* What RouteLoad read before it went per leg: all of route `k`'s legs pooled (-1: nothing
 * sampled). For the load report only, beside the judged reading. */
function PrismaticAI::RoutePooledLoadOn(table, k) {
	if (!table.rawin(k)) return -1;
	local load = 0, cap = 0;
	foreach (leg, e in table[k]) { load += e[0]; cap += e[1]; }
	return cap > 0 ? load * 100 / cap : -1;
}

/* How full, in percent, route `k` (RouteKey) ran over the recent heartbeats (RouteLoadOn); -1
 * while too little was sampled to say. */
function PrismaticAI::RouteLoad(k) {
	return PrismaticAI.RouteLoadOn(ROUTE_LOAD, k, AIDate.GetCurrentDate());
}

/* A ROUTE_LOAD table's size and sums in one line: Save logs it, the load after it logs it again. */
function PrismaticAI::RouteLoadDigest(table) {
	local routes = 0, legs = 0, load = 0, cap = 0, seen = 0;
	foreach (k, l in table) {
		routes++;
		foreach (leg, e in l) { legs++; load += e[0]; cap += e[1]; seen += e[2]; }
	}
	return routes + " route(s), " + legs + " leg(s), load " + load + ", capacity " + cap + ", samples " + seen;
}

/* ROUTE_LOAD for Save (restore.nut): the table itself, which holds only strings, integers, tables
 * and arrays, so saving it costs no copy; its digest goes to the log. */
function PrismaticAI::SaveRouteLoad() {
	AILog.Info("PrismaticAI: saved route loads: " + PrismaticAI.RouteLoadDigest(ROUTE_LOAD));
	return ROUTE_LOAD;
}

/* The well-formed part of a saved ROUTE_LOAD table `data`: route keys of at most
 * ROUTE_LOAD_KEY_MAX characters (at most ROUTE_LOAD_MAX_ROUTES of them), legs of four
 * non-negative integers; anything else is left out. */
function PrismaticAI::RouteLoadFromSave(data) {
	local t = {};
	if (typeof data != "table") return t;
	foreach (k, legs in data) {
		if (typeof k != "string" || k.len() > ROUTE_LOAD_KEY_MAX || typeof legs != "table" || t.len() >= ROUTE_LOAD_MAX_ROUTES) continue;
		local ok = {};
		foreach (leg, e in legs) {
			if (typeof leg != "string" || typeof e != "array" || e.len() != 4) continue;
			local good = true;
			foreach (x in e) if (typeof x != "integer" || x < 0) good = false;
			if (good) ok[leg] <- [e[0], e[1], e[2], e[3]];
		}
		if (ok.len() > 0) t[k] <- ok;
	}
	return t;
}

/* ROUTE_LOAD from the save (restore.nut RestoreFromSave); a save without it restores none. */
function PrismaticAI::RestoreRouteLoad(data) {
	ROUTE_LOAD = PrismaticAI.RouteLoadFromSave(data);
	AILog.Info("PrismaticAI: restored route loads: " + PrismaticAI.RouteLoadDigest(ROUTE_LOAD));
}

/* Whether RouteLoadSelfTest ran in this instance. */
ROUTE_LOAD_TESTED <- false;

/* Throws when `got` is not `want` (RouteLoadSelfTest). */
function PrismaticAI::RouteLoadExpect(name, got, want) {
	if (got != want) throw "PrismaticAI: route load self-test '" + name + "': got " + got + ", want " + want;
}

/* `heartbeats` heartbeats of the made-up route "1,2," from `table`, ten days apart from `date`,
 * each sampling `out` = [load, cap] on leg 1>2 and `back` on leg 2>1 (null: no sample there). */
function PrismaticAI::RouteLoadTrace(table, date, heartbeats, out, back) {
	for (local h = 0; h < heartbeats; h++) {
		local seen = {};
		if (out != null) seen["1>2"] <- [out[0], out[1], 1];
		if (back != null) seen["2>1"] <- [back[0], back[1], 1];
		table = PrismaticAI.FoldRouteLoads(table, {["1,2,"] = {legs = {["1>2"] = true, ["2>1"] = true}, seen = seen}}, date + 10 * h);
	}
	return table;
}

/* The route load's pure parts on made-up heartbeats, once per instance, from the first heartbeat:
 * a wrong answer throws, a Squirrel error that fails battle.py fitness (the gate) on every change.
 * RESEARCH-ONLY test hook; reads and changes nothing of the game. */
function PrismaticAI::RouteLoadSelfTest() {
	ROUTE_LOAD_TESTED = true;
	local d = 20000, k = "1,2,", n = 6;
	/* One-way (a freight ship): full out, empty back. Pooled it read half full. */
	local one = PrismaticAI.RouteLoadTrace({}, d, n, [100, 100], [0, 100]);
	PrismaticAI.RouteLoadExpect("one-way", PrismaticAI.RouteLoadOn(one, k, d + 10 * n), 100);
	PrismaticAI.RouteLoadExpect("one-way pooled", PrismaticAI.RoutePooledLoadOn(one, k), 50);
	/* Two-way, uneven: the busier direction decides. */
	local two = PrismaticAI.RouteLoadTrace({}, d, n, [60, 100], [20, 100]);
	PrismaticAI.RouteLoadExpect("two-way", PrismaticAI.RouteLoadOn(two, k, d + 10 * n), 60);
	/* An empty leg sampled often beside a loaded leg sampled once: not judged, not low. */
	local thin = PrismaticAI.RouteLoadTrace(PrismaticAI.RouteLoadTrace({}, d, 1, [100, 100], [0, 100]), d + 10, n, null, [0, 100]);
	PrismaticAI.RouteLoadExpect("under-sampled leg", PrismaticAI.RouteLoadOn(thin, k, d + 10 * n), -1);
	/* A leg of the orders never sampled: not judged. */
	local half = PrismaticAI.RouteLoadTrace({}, d, n, [100, 100], null);
	PrismaticAI.RouteLoadExpect("unsampled leg", PrismaticAI.RouteLoadOn(half, k, d + 10 * n), -1);
	/* Low both ways: the gate's case (load_add_min 50 refuses it). */
	local low = PrismaticAI.RouteLoadTrace({}, d, n, [20, 100], [10, 100]);
	PrismaticAI.RouteLoadExpect("low", PrismaticAI.RouteLoadOn(low, k, d + 10 * n), 20);
	/* Heartbeats where the route's vehicles do not run (loading, broken down): sums decay, the ratio
	 * stays, the reading holds while fresh. */
	local idle = PrismaticAI.RouteLoadTrace(one, d + 10 * n, 3, null, null);
	PrismaticAI.RouteLoadExpect("decay keeps the ratio", PrismaticAI.RouteLoadOn(idle, k, d + 10 * n + 30), 100);
	/* Stale: no sample for more than ROUTE_LOAD_FRESH_DAYS reads -1; with no vehicle left the
	 * route is dropped after ROUTE_LOAD_FORGET_DAYS. */
	local last = d + 10 * (n - 1);
	PrismaticAI.RouteLoadExpect("stale", PrismaticAI.RouteLoadOn(one, k, last + ROUTE_LOAD_FRESH_DAYS + 1), -1);
	local kept = PrismaticAI.FoldRouteLoads(one, {}, last + ROUTE_LOAD_FORGET_DAYS);
	PrismaticAI.RouteLoadExpect("kept while recent", kept.rawin(k), true);
	PrismaticAI.RouteLoadExpect("forgotten", PrismaticAI.FoldRouteLoads(one, {}, last + ROUTE_LOAD_FORGET_DAYS + 1).rawin(k), false);
	/* A leg of orders no vehicle has any more (1>3 of a sold vehicle's 1,2,3): dropped, so it cannot
	 * keep the route unjudged once stale. */
	local old_orders = PrismaticAI.FoldRouteLoads({["1,2,"] = {["3>1"] = [50, 100, 9, d - 400]}}, {}, d);
	local moved = PrismaticAI.RouteLoadTrace(PrismaticAI.FoldRouteLoads(one, {}, d), d + 10 * n, n, [100, 100], [0, 100]);
	moved[k]["3>1"] <- [50, 100, 9, d - 400];
	moved = PrismaticAI.RouteLoadTrace(moved, d + 20 * n, 1, [100, 100], [0, 100]);
	PrismaticAI.RouteLoadExpect("old orders' leg dropped", moved[k].rawin("3>1"), false);
	PrismaticAI.RouteLoadExpect("judged without it", PrismaticAI.RouteLoadOn(moved, k, d + 20 * n), 100);
	PrismaticAI.RouteLoadExpect("no vehicle, nothing recent: dropped", old_orders.rawin(k), false);
	/* Save round trip: the same table back, malformed entries left out. */
	PrismaticAI.RouteLoadExpect("round trip", PrismaticAI.RouteLoadDigest(PrismaticAI.RouteLoadFromSave(one)), PrismaticAI.RouteLoadDigest(one));
	local bad = {["3,4,"] = {["3>4"] = [1, 2, 3], ["4>3"] = [1, -2, 3, 4], ["x"] = "y"}, ["5,6,"] = 7};
	bad[k] <- one[k];
	PrismaticAI.RouteLoadExpect("malformed", PrismaticAI.RouteLoadDigest(PrismaticAI.RouteLoadFromSave(bad)), PrismaticAI.RouteLoadDigest(one));
	PrismaticAI.RouteLoadExpect("not a table", PrismaticAI.RouteLoadFromSave([1]).len(), 0);
	/* Leg identity: A>B and C>B are different legs; a depot-free two-stop list gives both ways. */
	PrismaticAI.RouteLoadExpect("leg into", PrismaticAI.LegInto([7, 8, 9], 1), "7>8");
	PrismaticAI.RouteLoadExpect("leg wraps", PrismaticAI.LegInto([7, 8, 9], 0), "9>7");
	PrismaticAI.RouteLoadExpect("leg skips same station", PrismaticAI.LegInto([7, 8, 8], 2), "7>8");
	PrismaticAI.RouteLoadExpect("leg of a gone station", PrismaticAI.LegInto([7, -1], 1), null);
	AILog.Info("PrismaticAI: route load self-test passed");
}

/* Whether route `k` takes one vehicle more by its load: it ran at least load_add_min percent full,
 * or it was not sampled enough to say (load_add_min 0: always). */
function PrismaticAI::RouteFillsMore(k) {
	local min_pct = max(0, AIController.GetSetting("load_add_min"));
	if (min_pct == 0) return true;
	local pct = PrismaticAI.RouteLoad(k);
	return pct < 0 || pct >= min_pct;
}

/* Whether another bus route is worth building (setting road_yield, percent; 0: always). Once any
 * road vehicle of ours is a year old: those vehicles earned, last year, at least road_yield percent
 * of their price between them. Before that: fewer than road_probes road routes run, so the first
 * ones show what the road earns on this map before more money goes into it. */
function PrismaticAI::RoadPays() {
	local pct = max(0, AIController.GetSetting("road_yield"));
	if (pct == 0) return true;
	local profit = 0, price = 0, judged = 0, routes = {};
	foreach (v, _ in AIVehicleList()) {
		if (AIVehicle.GetVehicleType(v) != AIVehicle.VT_ROAD) continue;
		routes[PrismaticAI.RouteKey(v)] <- true;
		if (AIVehicle.GetAge(v) < 365) continue;
		profit += AIVehicle.GetProfitLastYear(v);
		price += AIEngine.GetPrice(AIVehicle.GetEngineType(v));
		judged++;
	}
	if (judged == 0) return routes.len() < max(0, AIController.GetSetting("road_probes"));
	return profit * 100 >= pct * price;
}

/* The game year RoadReport last logged. */
ROAD_REPORT_YEAR <- -1;

/* Once a game year, the road fleet's yield in the log, like AirReport: per road route its
 * vehicles, the distance between its first two stops, whether both are in one town, how full it
 * ran (RouteLoad) and last year's profit per vehicle a year old; then the company's total and
 * RoadPays. RESEARCH-ONLY observability: it reads and logs, never acts. */
function PrismaticAI::RoadReport() {
	local year = AIDate.GetYear(AIDate.GetCurrentDate());
	if (year == ROAD_REPORT_YEAR) return;
	ROAD_REPORT_YEAR = year;
	local routes = {}, n = 0, judged = 0, profit = 0, price = 0;
	foreach (v, _ in AIVehicleList()) {
		if (AIVehicle.GetVehicleType(v) != AIVehicle.VT_ROAD) continue;
		local k = PrismaticAI.RouteKey(v);
		if (!routes.rawin(k)) routes[k] <- {sample = v, n = 0, judged = 0, profit = 0};
		local r = routes[k];
		r.n++;
		n++;
		if (AIVehicle.GetAge(v) < 365) continue;
		local p = AIVehicle.GetProfitLastYear(v);
		r.judged++;
		r.profit += p;
		judged++;
		profit += p;
		price += AIEngine.GetPrice(AIVehicle.GetEngineType(v));
	}
	if (n == 0) return;
	foreach (k, r in routes) {
		local v = r.sample, tiles = [];
		for (local i = 0; i < AIOrder.GetOrderCount(v) && tiles.len() < 2; i++) {
			local st = AIStation.GetStationID(AIOrder.GetOrderDestination(v, i));
			if (AIStation.IsValidStation(st)) tiles.push(AIStation.GetLocation(st));
		}
		local dist = tiles.len() >= 2 ? AIMap.DistanceManhattan(tiles[0], tiles[1]) : 0;
		local kind = (tiles.len() >= 2 && AITile.GetClosestTown(tiles[0]) == AITile.GetClosestTown(tiles[1])) ? "town" : "intercity";
		AILog.Info("PrismaticAI: road report " + year + ": route " + k + " " + kind + " " + dist + " tiles, " + r.n + " vehicle(s) running " +
			PrismaticAI.RouteLoad(k) + "% full, " + r.judged + " a year old, " + (r.judged > 0 ? r.profit / r.judged : 0) + " a vehicle last year (price " +
			AIEngine.GetPrice(AIVehicle.GetEngineType(v)) + ")");
	}
	AILog.Info("PrismaticAI: road report " + year + ": " + n + " vehicle(s) on " + routes.len() + " route(s), " + judged + " a year old earned " + profit +
		" last year, " + (judged > 0 ? profit / judged : 0) + " a vehicle, " + (price > 0 ? profit * 100 / price : 0) + "% of their price; another route: " +
		(PrismaticAI.RoadPays() ? "yes" : "no"));
}

/* The game year LoadReport last logged. */
LOAD_REPORT_YEAR <- -1;

/* Once a game year, every sampled route's load in the log: its kind, each leg's decayed load,
 * samples and the age of its last one, the pooled reading RouteLoad gave before it went per leg,
 * and the judged one the load_add_min gate reads (RouteLoad). RESEARCH-ONLY observability: it
 * reads and logs, never acts, so one match shows both measures on the same vehicles. */
function PrismaticAI::LoadReport() {
	local year = AIDate.GetYear(AIDate.GetCurrentDate());
	if (year == LOAD_REPORT_YEAR) return;
	LOAD_REPORT_YEAR = year;
	local date = AIDate.GetCurrentDate(), kinds = {};
	foreach (v, _ in AIVehicleList()) {
		local type = AIVehicle.GetVehicleType(v);
		kinds[PrismaticAI.RouteKey(v)] <- (type == AIVehicle.VT_AIR) ? "air" : ((type == AIVehicle.VT_WATER) ? "water" : "road");
	}
	foreach (k, legs in ROUTE_LOAD) {
		local s = "";
		foreach (leg, e in legs) {
			s += (s == "" ? "" : ", ") + leg + " " + (e[1] > 0 ? e[0] * 100 / e[1] : -1) + "% (" + e[2] + " samples, last " +
				(e[2] > 0 ? (date - e[3]) + " days ago" : "never") + ")";
		}
		AILog.Info("PrismaticAI: load report " + year + ": route " + k + " " + (kinds.rawin(k) ? kinds[k] : "gone") + ", legs " + s +
			"; pooled " + PrismaticAI.RoutePooledLoadOn(ROUTE_LOAD, k) + "%, judged " + PrismaticAI.RouteLoad(k) + "%");
	}
}

/* Surplus to put to work (steward on): money above this many reserves, and above the setting
 * invest_min, funds more vehicles. */
const INVEST_SURPLUS_RESERVES = 20;

/* Put idle money to work: one more vehicle on the route whose judged vehicles (a year old) earned
 * the most per vehicle last year, while that is above a third of the vehicle's price and the route
 * is under its cap. The winner of the LAN AI battle grew its fleet tenfold while PrismaticAI sat on
 * millions with ~30 vehicles; waiting cargo alone never called for more. Road, air and water: rail
 * lines grow through the steward's targets (lines.nut, steward.nut). */
function PrismaticAI::InvestSurplus(b) {
	local money = AICompany.GetBankBalance(AICompany.COMPANY_SELF);
	/* With invest_borrow the unused loan counts too (AAAHogEx plans against balance + unused loan). */
	local usable = money + (b.invest_borrow == 1 ? AICompany.GetMaxLoanAmount() - AICompany.GetLoanAmount() : 0);
	if (usable < max(b.invest_min, INVEST_SURPLUS_RESERVES * b.cash_reserve)) return;
	local routes = {};
	local all = AIVehicleList();
	for (local v = all.Begin(); !all.IsEnd(); v = all.Next()) {
		if (this.selling.rawin(v)) continue;
		local type = AIVehicle.GetVehicleType(v);
		if (type != AIVehicle.VT_ROAD && type != AIVehicle.VT_AIR && type != AIVehicle.VT_WATER) continue;
		local k = PrismaticAI.RouteKey(v);
		if (k == "") continue;
		if (!routes.rawin(k)) routes[k] <- {sample = v, count = 0, profit = 0, judged = 0, type = type};
		local r = routes[k];
		r.count++;
		if (AIVehicle.GetAge(v) >= 365) { r.profit += AIVehicle.GetProfitLastYear(v); r.judged++; }
	}
	local best = null, best_ppv = 0;
	foreach (k, r in routes) {
		local cap = (r.type == AIVehicle.VT_AIR) ? b.invest_air_cap : ((r.type == AIVehicle.VT_WATER) ? b.ships_cap : b.invest_road_cap);
		if (r.judged == 0 || r.count >= cap) continue;
		/* A rich cap (rich.nut) above what the airports hold would only jam them. */
		if (r.type == AIVehicle.VT_AIR && !PrismaticAI.RouteHasAirRoom(r.sample)) continue;
		/* Nor where its planes already fly part empty (air_add_full, AirRouteHasDemand). */
		if (r.type == AIVehicle.VT_AIR && !PrismaticAI.AirRouteHasDemand(r.sample)) continue;
		/* Nor where its vehicles run part empty over the last heartbeats (load_add_min, RouteLoad):
		 * a vehicle more there shares the same passengers and adds only its running cost. */
		if (!PrismaticAI.RouteFillsMore(k)) continue;
		/* At most as many unjudged vehicles (under a year old) as judged ones: the profit per vehicle
		 * counts only the judged, so it does not fall as vehicles are added, and without this GA
		 * g276.brainSafe1 (OpenTTD seed 1878134858, slot 0) put 50 buses on one route at 1810 a year
		 * each and sold 96 vehicles over the game as each new one lost money. */
		if (r.count - r.judged >= r.judged) continue;
		local ppv = r.profit / r.judged;
		if (ppv * b.invest_ppv_div < AIEngine.GetPrice(AIVehicle.GetEngineType(r.sample))) continue;
		if (ppv > best_ppv) { best_ppv = ppv; best = r; }
	}
	if (best == null) return;
	local depot = PrismaticAI.DepotFor(best.sample);
	if (depot == -1) return;
	local price = AIEngine.GetPrice(AIVehicle.GetEngineType(best.sample));
	if (money < price + b.cash_reserve) {
		if (b.invest_borrow != 1) return;
		local step = AICompany.GetLoanInterval();
		local want = AICompany.GetLoanAmount() + ((price + b.cash_reserve - money) / step + 1) * step;
		if (want > AICompany.GetMaxLoanAmount() || !AICompany.SetLoanAmount(want)) return;
	}
	local nv = AIVehicle.CloneVehicle(depot, best.sample, true);
	if (AIVehicle.IsValidVehicle(nv)) {
		AIVehicle.StartStopVehicle(nv);
		AILog.Info("PrismaticAI: invest: " + best_ppv + " a year per vehicle on route " + PrismaticAI.RouteKey(best.sample) +
			"; added vehicle " + nv + " (" + (best.count + 1) + " on the route, money " + money + ")");
	}
}

/* The game year AirReport last logged. */
AIR_REPORT_YEAR <- -1;

/* Once a game year, the air fleet's yield in the log: per air route its planes, the distance
 * between its airports, the airport types, the engines and last year's profit per plane a year
 * old, then the company's total. RESEARCH-ONLY observability: it reads and logs, never acts, so
 * the battle's logs (battle.py ablate --log-dir) measure air income per aircraft, the gap the
 * owner's co-play game showed (2026-11-22, seed 20261122, 1979: 17,393 a plane for PrismaticAI's
 * 52 aircraft, 90,050 for AAAHogEx's). */
function PrismaticAI::AirReport() {
	local year = AIDate.GetYear(AIDate.GetCurrentDate());
	if (year == AIR_REPORT_YEAR) return;
	AIR_REPORT_YEAR = year;
	local routes = {}, planes = 0, judged = 0, profit = 0, losing = 0, all = AIList();
	foreach (v, _ in AIVehicleList()) {
		if (AIVehicle.GetVehicleType(v) != AIVehicle.VT_AIR) continue;
		local k = PrismaticAI.RouteKey(v);
		if (!routes.rawin(k)) routes[k] <- {sample = v, n = 0, judged = 0, profit = 0, engines = {}, planes = AIList()};
		local r = routes[k];
		r.n++;
		r.planes.AddItem(v, 0);
		all.AddItem(v, 0);
		planes++;
		r.engines[AIEngine.GetName(AIVehicle.GetEngineType(v))] <- true;
		if (AIVehicle.GetAge(v) < 365) continue;
		local p = AIVehicle.GetProfitLastYear(v);
		r.judged++;
		r.profit += p;
		judged++;
		profit += p;
		if (p < 0) losing++;
	}
	if (planes == 0) return;
	foreach (k, r in routes) {
		local v = r.sample, ports = "", tiles = [];
		for (local i = 0; i < AIOrder.GetOrderCount(v); i++) {
			/* An order's destination tile need not be an airport tile: take one of the station's. */
			local st = AIStation.GetStationID(AIOrder.GetOrderDestination(v, i));
			if (!AIStation.IsValidStation(st)) continue;
			local at = AITileList_StationType(st, AIStation.STATION_AIRPORT);
			if (at.IsEmpty()) continue;
			tiles.push(AIStation.GetLocation(st));
			ports += (ports == "" ? "" : "/") + AIAirport.GetAirportType(at.Begin()) + "@" + PrismaticAI.AirRoutesAt(st);
		}
		local dist = tiles.len() >= 2 ? AIMap.DistanceManhattan(tiles[0], tiles[1]) : 0;
		local engines = "";
		foreach (e, _ in r.engines) engines += (engines == "" ? "" : ",") + e;
		AILog.Info("PrismaticAI: air report " + year + ": route " + k + " " + dist + " tiles, airports (type@routes) " + ports +
			", " + r.n + " plane(s) flying " + PrismaticAI.AirLoadPercent(r.planes) + "% full, " + r.judged + " a year old, " + (r.judged > 0 ? r.profit / r.judged : 0) +
			" a plane last year (" + engines + ")");
	}
	AILog.Info("PrismaticAI: air report " + year + ": " + planes + " plane(s) on " + routes.len() + " route(s) flying " + PrismaticAI.AirLoadPercent(all) + "% full, " + judged +
		" a year old earned " + profit + " last year, " + (judged > 0 ? profit / judged : 0) + " a plane, " + losing + " lost money");
}

function PrismaticAI::ManageFleet(reserve) {
	PrismaticAI.AirReport();
	PrismaticAI.RoadReport();
	PrismaticAI.LoadReport();
	PrismaticAI.SampleRouteLoads();
	local routes = {};
	local list = AIVehicleList();
	/* Planes per air route that are not on their way to be sold. With air_keep_last on (AIR_KEEP_LAST,
	 * main.nut) the last one is never sold: on
	 * OpenTTD seed 725554694 (company 2) every plane lost money in 1964-66, the seller took the last
	 * of each route, and with no plane left to clone the company never flew again and ended among
	 * the weakest AIs. The default, which kept one plane on its first route, grew it back to 12
	 * planes at 23k a year each. */
	local flying = {};
	for (local v = list.Begin(); !list.IsEnd(); v = list.Next()) {
		if (AIVehicle.GetVehicleType(v) != AIVehicle.VT_AIR || this.selling.rawin(v)) continue;
		local k = PrismaticAI.RouteKey(v);
		flying[k] <- (flying.rawin(k) ? flying[k] : 0) + 1;
	}
	for (local v = list.Begin(); !list.IsEnd(); v = list.Next()) {
		/* Selling: two years old, losing money last year and this year. */
		if (this.selling.rawin(v)) {
			if (AIVehicle.IsStoppedInDepot(v)) {
				AILog.Info("PrismaticAI: fleet: sold unprofitable vehicle " + v + " at tile " + AIVehicle.GetLocation(v));
				AIVehicle.SellVehicle(v);
				delete this.selling[v];
			}
			continue;
		}
		if (AIVehicle.GetAge(v) > 730 && AIVehicle.GetProfitLastYear(v) < 0 && AIVehicle.GetProfitThisYear(v) < 0) {
			local air = AIVehicle.GetVehicleType(v) == AIVehicle.VT_AIR;
			if (air && AIR_KEEP_LAST == 1 && flying[PrismaticAI.RouteKey(v)] <= 1) continue; /* the route's last plane */
			/* The fleet's one selling path (events.nut SendToSell). */
			if (this.SendToSell(v, "PrismaticAI: fleet: vehicle " + v + " lost money two years running; sending it to be sold")) {
				if (air) flying[PrismaticAI.RouteKey(v)]--;
			}
			continue;
		}
		local k = PrismaticAI.RouteKey(v);
		if (k == "") continue;
		if (!routes.rawin(k)) routes[k] <- {sample = v, count = 0, newest = v};
		routes[k].count++;
		if (AIVehicle.GetAge(v) < AIVehicle.GetAge(routes[k].newest)) routes[k].newest = v;
	}
	foreach (k, r in routes) {
		local v = r.sample;
		local type = AIVehicle.GetVehicleType(v);
		if (type == AIVehicle.VT_RAIL) continue;
		/* Planes per air route: 4, or 8 with the steward on (autopilot): in the battle the winner ran
		 * 10-14 planes on its first routes by 1962 and its air profit funded everything else. */
		/* Ships: ships_cap (ships.nut). */
		local cap_limit = (type == AIVehicle.VT_AIR) ? (this.steward_on ? this.air_cap : 4) : ((type == AIVehicle.VT_WATER) ? this.ship_cap : 8);
		if (r.count >= cap_limit) continue;
		/* The vehicle's own cargo: a ship refitted at purchase has no room for its engine's. */
		local cargo = PrismaticAI.VehicleCargo(v);
		local cap = (cargo == -1) ? 0 : AIVehicle.GetCapacity(v, cargo);
		if (cap <= 0) continue;
		/* What waits for this route: at each stop, the cargo bound for the route's next stop
		 * (GetCargoWaitingVia). Under cargodist much of a station's cargo waits for other next hops
		 * and would never board here (openttd-a0's link audit caught the over-adding). */
		local waiting = 0, where = -1;
		local n_orders = AIOrder.GetOrderCount(v);
		for (local i = 0; i < n_orders; i++) {
			local tile = AIOrder.GetOrderDestination(v, i);
			local st = AIStation.GetStationID(tile);
			local next = AIStation.GetStationID(AIOrder.GetOrderDestination(v, (i + 1) % n_orders));
			if (!AIStation.IsValidStation(st) || !AIStation.IsValidStation(next)) continue;
			local w = AIStation.GetCargoWaitingVia(st, next, cargo);
			if (w > waiting) { waiting = w; where = tile; }
		}
		/* Too many by the game's own link graph: on a two-stop route the planned monthly flow each way
		 * (AIStation.GetCargoPlannedVia) needs max(1, ceil(flow / monthly capacity of one vehicle))
		 * vehicles; the monthly capacity is the vehicle's capacity times its round trips a month
		 * (0.036 tiles a day per km/h, .ai knowledge cargo-payment-and-vehicle-speed). Judged once the
		 * newest vehicle is 120 days old, so the link graph has measured the route. */
		local stops = [];
		for (local i = 0; i < AIOrder.GetOrderCount(v); i++) {
			local st = AIStation.GetStationID(AIOrder.GetOrderDestination(v, i));
			if (!AIStation.IsValidStation(st)) continue;
			local seen = false;
			foreach (x in stops) if (x == st) seen = true; /* no Array.find in this Squirrel */
			if (!seen) stops.push(st);
		}
		if (stops.len() == 2 && r.count > 1 && type != AIVehicle.VT_RAIL && AIVehicle.GetAge(r.newest) > 120) {
			local flow = max(AIStation.GetCargoPlannedVia(stops[0], stops[1], cargo), AIStation.GetCargoPlannedVia(stops[1], stops[0], cargo));
			local tiles = AIMap.DistanceManhattan(AIStation.GetLocation(stops[0]), AIStation.GetLocation(stops[1]));
			local kmh = max(1, AIEngine.GetMaxSpeed(AIVehicle.GetEngineType(v)));
			local round_days = 2 * tiles * 1000 / (kmh * 36) + 4;
			local monthly = max(1, cap * 30 / max(1, round_days));
			local needed = max(1, (flow + monthly - 1) / monthly);
			if (flow > 0 && r.count > needed) {
				this.SendToSell(r.newest, "PrismaticAI: fleet: link flow " + flow + "/month needs " + needed + " vehicle(s) of " + monthly +
					"/month, route has " + r.count + "; selling vehicle " + r.newest);
				continue;
			}
		}
		/* Too many by waiting cargo, where the link graph has no answer yet: almost nothing waits at any
		 * stop for 6 heartbeats in a row and the route has more than one vehicle. */
		if (waiting * 4 < cap && r.count > 1 && !PrismaticAI.RouteEarns(k)) {
			local n = this.idle.rawin(k) ? this.idle[k] + 1 : 1;
			this.idle[k] <- n;
			if (n >= 6) {
				this.idle[k] <- 0;
				local newest = -1, newest_age = 1 << 30;
				local all = AIVehicleList();
				for (local u = all.Begin(); !all.IsEnd(); u = all.Next()) {
					if (PrismaticAI.RouteKey(u) == k && AIVehicle.GetAge(u) < newest_age && !this.selling.rawin(u)) { newest = u; newest_age = AIVehicle.GetAge(u); }
				}
				if (newest != -1) this.SendToSell(newest, "PrismaticAI: fleet: " + r.count + " vehicles on a route where " + waiting +
					" wait (capacity " + cap + "); selling vehicle " + newest);
			}
			continue;
		}
		this.idle[k] <- 0;
		/* Air, learned from AAAHogEx: a plane more while both airports have passengers waiting, not
		 * only when one end piles up 1.5 loads (it ran twice our planes on the same routes). */
		local both_ok = false;
		if (type == AIVehicle.VT_AIR && this.air_add_waiting > 0 && stops.len() == 2) {
			local w0 = AIStation.GetCargoWaiting(stops[0], cargo), w1 = AIStation.GetCargoWaiting(stops[1], cargo);
			both_ok = min(w0, w1) > this.air_add_waiting;
			if (both_ok) { waiting = min(w0, w1); where = AIStation.GetLocation(stops[0]); }
		}
		if (!both_ok && waiting * 2 <= cap * 3) continue;
		/* And never above what the link's planned flow needs plus one, once the link graph knows it. */
		if (stops.len() == 2 && !both_ok) {
			local flow = max(AIStation.GetCargoPlannedVia(stops[0], stops[1], cargo), AIStation.GetCargoPlannedVia(stops[1], stops[0], cargo));
			local tiles = AIMap.DistanceManhattan(AIStation.GetLocation(stops[0]), AIStation.GetLocation(stops[1]));
			local kmh = max(1, AIEngine.GetMaxSpeed(AIVehicle.GetEngineType(v)));
			local monthly = max(1, cap * 30 / max(1, 2 * tiles * 1000 / (kmh * 36) + 4));
			if (flow > 0 && r.count >= (flow + monthly - 1) / monthly + 1) continue;
		}
		if (type == AIVehicle.VT_AIR && !PrismaticAI.RouteHasAirRoom(v)) continue;
		if (type == AIVehicle.VT_AIR && !PrismaticAI.AirRouteHasDemand(v)) continue;
		if (!PrismaticAI.RouteFillsMore(k)) continue; /* load_add_min, as in InvestSurplus */
		/* Never a vehicle more on a route whose year-old vehicles lost money last year, whatever the
		 * waiting cargo says. With air_full_load and a low air_add_waiting, GA g276.brainSafe1 (OpenTTD
		 * seed 1878134858, slot 0) put 17 planes on 3 routes that lost 42.7k a year between them, and
		 * ended last. */
		if (!PrismaticAI.RouteEarns(k)) continue;
		if (AICompany.GetBankBalance(AICompany.COMPANY_SELF) < reserve) return;
		local depot = PrismaticAI.DepotFor(v);
		if (depot == -1) continue;
		local nv = AIVehicle.CloneVehicle(depot, v, true);
		if (AIVehicle.IsValidVehicle(nv)) {
			AIVehicle.StartStopVehicle(nv);
			AILog.Info("PrismaticAI: fleet: " + waiting + " " + AICargo.GetCargoLabel(cargo) + " waiting at tile " + where +
				" for a capacity of " + cap + "; added vehicle " + nv + " (" + (r.count + 1) + " on the route)");
		}
	}
}
