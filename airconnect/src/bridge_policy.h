/* Who may talk to the bridge. Set once from the environment, never from the network. */
#pragma once

#include <stdbool.h>
#include <netinet/in.h>

/* Reads AIRCONNECT_SENDERS (private IPv4 network, /16 to /32) and AIRCONNECT_SPEAKER
 * (one private IPv4 address). False if any is missing or invalid: do not start then. */
bool bridge_policy_load(void);

/* AirPlay senders: RTSP control, RTP audio and mDNS queries. */
bool bridge_sender_allowed(struct in_addr address);

/* The speaker: UPnP, Cast and the audio stream it fetches. */
bool bridge_speaker_allowed(struct in_addr address);
struct in_addr bridge_speaker_address(void);

/* True for "http://<speaker>[:port][/...]" only. */
bool bridge_speaker_url_allowed(const char *url);
