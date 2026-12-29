#include "bridge_policy.h"

#include <arpa/inet.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>

/* select() cannot handle descriptors from 1024 up, so never hand them out. */
#define MAX_DESCRIPTORS 512
#define MAX_URL 249

static uint32_t sender_network, sender_mask, speaker;
static bool loaded;

static bool parse_address(const char *text, uint32_t *address) {
	struct in_addr value;

	if (!text || inet_pton(AF_INET, text, &value) != 1) return false;
	*address = ntohl(value.s_addr);
	return true;
}

/* Private, link-local and, for tests, loopback addresses. Never a public one. */
static bool is_local(uint32_t address) {
	return (address & 0xff000000) == 0x0a000000 || (address & 0xfff00000) == 0xac100000 ||
		   (address & 0xffff0000) == 0xc0a80000 || (address & 0xffff0000) == 0xa9fe0000 ||
		   (address & 0xff000000) == 0x7f000000;
}

static bool parse_network(const char *text, uint32_t *network, uint32_t *mask) {
	char address[INET_ADDRSTRLEN];
	const char *slash = text ? strchr(text, '/') : NULL;
	unsigned prefix = 0;

	if (!slash || (size_t) (slash - text) >= sizeof(address)) return false;
	memcpy(address, text, slash - text);
	address[slash - text] = '\0';

	const char *digits = slash + 1;
	if (strlen(digits) != 2 || strspn(digits, "0123456789") != 2) return false;
	prefix = (digits[0] - '0') * 10 + (digits[1] - '0');
	if (prefix < 16 || prefix > 32) return false;

	*mask = 0xffffffffu << (32 - prefix);
	/* Host bits have to be zero, so that a typing error does not go unnoticed. */
	return parse_address(address, network) && is_local(*network) && !(*network & ~*mask);
}

bool bridge_policy_load(void) {
	struct rlimit limit;

	loaded = false;

	if (!parse_network(getenv("AIRCONNECT_SENDERS"), &sender_network, &sender_mask)) {
		fputs("AIRCONNECT_SENDERS must be a private IPv4 network such as 192.168.1.0/24\n", stderr);
		return false;
	}

	if (!parse_address(getenv("AIRCONNECT_SPEAKER"), &speaker) || !is_local(speaker)) {
		fputs("AIRCONNECT_SPEAKER must be the private IPv4 address of the speaker\n", stderr);
		return false;
	}

	if (getrlimit(RLIMIT_NOFILE, &limit)) return false;
	if (limit.rlim_cur > MAX_DESCRIPTORS) {
		limit.rlim_cur = MAX_DESCRIPTORS;
		if (setrlimit(RLIMIT_NOFILE, &limit)) return false;
	}

	loaded = true;
	return true;
}

bool bridge_sender_allowed(struct in_addr address) {
	return loaded && (ntohl(address.s_addr) & sender_mask) == sender_network;
}

bool bridge_speaker_allowed(struct in_addr address) {
	return loaded && ntohl(address.s_addr) == speaker;
}

struct in_addr bridge_speaker_address(void) {
	struct in_addr address = { .s_addr = htonl(loaded ? speaker : INADDR_NONE) };
	return address;
}

bool bridge_speaker_url_allowed(const char *url) {
	static const char scheme[] = "http://";
	char host[INET_ADDRSTRLEN];
	struct in_addr address;

	/* A longer one would be truncated where it is stored. */
	if (!url || strlen(url) > MAX_URL || strncmp(url, scheme, sizeof(scheme) - 1)) return false;

	/* Anything unusual, such as user information, fails to parse as an address. */
	url += sizeof(scheme) - 1;
	size_t length = strcspn(url, ":/");
	if (length >= sizeof(host)) return false;
	memcpy(host, url, length);
	host[length] = '\0';
	if (inet_pton(AF_INET, host, &address) != 1 || !bridge_speaker_allowed(address)) return false;

	url += length;
	if (*url == ':') {
		size_t digits = strspn(++url, "0123456789");
		if (!digits || digits > 5 || atoi(url) < 1 || atoi(url) > 65535) return false;
		url += digits;
	}
	if (*url && *url != '/') return false;

	/* Spaces and control characters would end up in a request line. */
	for (; *url; url++) if (*url <= ' ' || *url > '~' || *url == '@') return false;
	return true;
}
