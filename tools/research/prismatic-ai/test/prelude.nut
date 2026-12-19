/* API doubles: only effects are replaced. Tests load and call the production .nut files. */
class PrismaticAI {
	steward_on = true;
	self_targets = null;
	selling = null;
	resizing = null;
	lost = null;
}
RAIL_LINES <- [];
SETTINGS <- {};
TRAINS <- {};
DAY <- 0;
MESSAGES <- [];
class AIController { static function GetSetting(k) { return SETTINGS.rawin(k) ? SETTINGS[k] : null; } }
class AICompany { static COMPANY_SELF = 0; static function GetBankBalance(c) { return 1000000; } }
class AILog {
	static function Info(s) { MESSAGES.push(s); }
	static function Warning(s) { MESSAGES.push(s); }
}
class AIDate { static function GetCurrentDate() { return DAY; } }
class AIVehicle {
	static VT_RAIL = 0; static VS_RUNNING = 0; static VS_STOPPED = 1;
	static VS_IN_DEPOT = 2; static VS_AT_STATION = 3; static VS_BROKEN = 4; static VS_CRASHED = 5;
	static function IsValidVehicle(v) { return TRAINS.rawin(v); }
	static function GetState(v) { return TRAINS[v].state; }
	static function GetLocation(v) { return TRAINS[v].tile; }
	static function GetCurrentSpeed(v) { return TRAINS[v].speed; }
	static function GetVehicleType(v) { return VT_RAIL; }
}
function AIVehicleList() { return TRAINS; }
function min(a,b) { return a < b ? a : b; }
function max(a,b) { return a > b ? a : b; }
function check(ok, why) { if (!ok) throw why; }
