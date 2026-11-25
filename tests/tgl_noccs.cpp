// Contract: TGLNoCCS::uniqueKey, the site selection for the opt-in -wex-noccs
// rename (kern_tgl_noccs.hpp). Basis: the donor reads EnableMultiContext once in
// populateAccelConfig; renaming that NUL-terminated string makes it read its code
// default 0. Only an unambiguous match may be patched.
//
// Tested path: the pure selector over byte images. Counterexamples: absent key,
// two occurrences, a longer name sharing the prefix (no NUL after the key), a
// key cut off by the image end, an image shorter than the key and a null image
// select nothing. The Lilu lookup patch, the boot argument gate and the donor
// reading its default are boundaries; the installed AppleIntelTGLGraphics for
// WhateverXe Graphics 0.4.5 contains the key exactly once.
#include "kern_tgl_noccs.hpp"
#include <cassert>
#include <cstdio>
#include <string>

static const uint8_t *bytes(const std::string &s) {return reinterpret_cast<const uint8_t *>(s.data());}

int main() {
	using namespace TGLNoCCS;
	const std::string k("EnableMultiContext\0",19);
	uint32_t count=0;
	{
		const std::string image="prefix"+k+"suffix";
		const auto site=uniqueKey(bytes(image),image.size(),count);
		assert(site==bytes(image)+6 && count==1);
	}
	{
		const std::string image=k+"middle"+k;
		assert(!uniqueKey(bytes(image),image.size(),count) && count==2);
	}
	{
		const std::string image="EnableMultiContextX"+std::string(1,'\0')+"rest";
		assert(!uniqueKey(bytes(image),image.size(),count) && count==0);
	}
	{
		const std::string image="xxEnableMultiContext"; // no terminating NUL inside the image
		assert(!uniqueKey(bytes(image),image.size(),count) && count==0);
	}
	{
		const std::string image="nothing here";
		assert(!uniqueKey(bytes(image),image.size(),count) && count==0);
	}
	assert(!uniqueKey(bytes(k),k.size()-1,count) && count==0);
	assert(!uniqueKey(nullptr,100,count) && count==0);
	// The rename keeps the length and differs only in the last character.
	assert(sizeof(key)==sizeof(renamed) && !memcmp(key,renamed,sizeof(key)-2) && key[sizeof(key)-2]!=renamed[sizeof(renamed)-2]);
	puts("8 noccs cases passed: unique NUL-terminated key selected; absent, duplicate, longer name, truncated, short and null images untouched");
}
