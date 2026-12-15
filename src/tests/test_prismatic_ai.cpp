/* RESEARCH-ONLY: execute the actual PrismaticAI Squirrel functions with deterministic API doubles. */

/** @file test_prismatic_ai.cpp Tests that run PrismaticAI's own Squirrel functions against deterministic API doubles. */

#include "../stdafx.h"

#ifdef OTTD_PRISMATIC_MCP_SERVER
#include "../3rdparty/catch2/catch.hpp"
#include "../game/game_instance.hpp"
#include "../script/script_instance.hpp"
#include "../script/squirrel.hpp"
#include <squirrel.h>
#include <filesystem>
#include <fstream>
#include "../safeguards.h"

class PrismaticBotFixture {
	GameInstance game{};
	ScriptObject::ActiveInstance active{game};
	Squirrel engine{"test"};
	ScriptAllocatorScope scope{&engine};

public:
	void Run(std::string_view text)
	{
		auto vm = engine.GetVM();
		REQUIRE(sq_compilebuffer(vm, text, "PrismaticAI regression", SQTrue) == SQ_OK);
		sq_pushroottable(vm);
		auto result = sq_call(vm, 1, SQFalse, SQTrue);
		if (result != SQ_OK) {
			sq_getlasterror(vm);
			std::string_view error;
			sq_getstring(vm, -1, error);
			INFO(error);
			REQUIRE(result == SQ_OK);
		}
	}

	void Load(std::string_view file)
	{
		auto root = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path();
		std::ifstream stream(root / "tools/research/prismatic-ai" / file);
		REQUIRE(stream.good());
		Run(std::string(std::istreambuf_iterator<char>(stream), {}));
	}
};

TEST_CASE_METHOD(PrismaticBotFixture, "PrismaticAI recovery obeys lifecycle and measured progress", "[prismatic_mcp][prismatic_ai]")
{
	Load("test/prelude.nut");
	for (auto file : {"PrismaticAI/rail.nut", "PrismaticAI/lines.nut", "PrismaticAI/steward.nut", "PrismaticAI/events.nut"}) Load(file);
	Load("test/recovery.nut");
}
#endif
