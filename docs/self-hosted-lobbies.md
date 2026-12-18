# Self-hosted lobbies

The host runs AC's dedicated server on their PC; Map2Lap connects out to the relay on the VPS and guests come in
through it, so hosts behind DS-Lite or carrier-grade NAT need no port forwarding. The site lists lobbies and keeps their
members (its API: the private map2lap-site repo, `docs/api.md`).

| What | Where |
|---|---|
| Lobby lifecycle on the host, phases, site requests | `src/app/lobby.py` |
| Relay client and wire protocol | `src/app/relaytunnel.py` |
| acServer config, race wait | `src/app/acserver.py` |
| Grid size of a lobby, fresh track data | `src/app/lobbyfresh.py` (`MAX_PLAYERS`) |
| Does a guest's build drive like the host's? | `src/app/lobbydigest.py` (`driving_checksum`) |
| The page | `ui/src/components/HostPanel.tsx`, `SelfHosted.tsx`, `LobbyDetails.tsx` |

## Rules and traps

- Personal tracks: guests build from the track code; published Map2Lap tracks need a matching installation; Kunos
  tracks need the selected layout and its content.
- **The driving checksum covers only what AC drives on** (kn5 node names, mesh geometry, node matrices,
  `data/surfaces.ini`), not textures, materials or the AI line: numpy's CPU dispatch changes those bytes across
  machines while the geometry stays identical.
- Areas and free-roam Routes offer Practice only (`lobby.sessions`).
- The installation key and acServer's passwords stay in the app process; the page sees neither.
- Drivers return to the lobby when the host exits AC.
