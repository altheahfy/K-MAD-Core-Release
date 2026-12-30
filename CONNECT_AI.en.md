<!-- kmad-index:start -->
# Connect to K-MAD

Guide one meaningful step at a time. Give the verified path to its destination and a short sign of success. Keep the full guide and later steps out of chat. Check what you can. Ask at a choice, consent or blocker. Use labels and errors first. Ask for a cropped, redacted screenshot only if text cannot resolve the issue.

Read the current guide through Core MCP, or read the supplied CONNECT_AI.en.md before connecting. If it is inaccessible, ask once for the file or the Core intro. See capability.

Choose File → New project, pick a name and folder and save, or choose File → Open… for an existing .kmad. Keep the intended Project if its name and Matrix already appear.

Connect Strategy, Author, then Reviewer. Each AI verifies its role and a protected Project read. That completes a connection-only request.

Use en/index and its contentDigest to read what you need. On STALE reread en/index. For development and the To Do List, read en/index in kmad_read_matrix_guide.
<!-- kmad-index:end -->

<!-- kmad-capability:start -->
## Choose a connection method

For a new local connection, go to Connection → intended role → AI connection settings → Connect a new AI → Local connection (stdio) → Individual connection settings…. For an existing registration choose Registered AI settings and connection status under AI connection settings. For an AI that cannot read files, select Instructions for an AI that cannot read files under Connect a new AI and hand over the intro once. Help has Open connection guide folder and Copy first-time instructions for AI. If the request arrives by itself, obtain the matching guide before giving exact steps. Reuse verified settings and report deferred roles as unverified. The Operator handles sign-in, consent, and role assignment.

Use a local stdio bridge if the client can launch a program on this Windows PC. A Tunnel client can use the stdio adapter to reach the Core-controlled Remote endpoint. Use the Streamable HTTP HTTPS setup only if the intended client supports it and the Operator has selected the shared environment and scope. A product name alone is insufficient. Check the real client form (desktop app, web, or local coding interface), existing connection settings, and the Operator's intent. Choose an existing authorized connection where possible.

For Work, prefer local stdio when it can run on the Windows host you verified. If needed for the intended work, use a Tunnel the Operator authorizes and distinguish required setup from optional automatic startup. Confirm a reusable registration with a fresh tools list and `kmad_connection_check`. Suggest naming or pinning a conversation only if the client supports it.

<!-- kmad-capability:end -->

<!-- kmad-connection-summary:start -->
## Connection and recovery summary

First verify the installation and selected project. Reuse a valid saved runtime setting and the participant's existing credentials. Read a fresh `tools/list`, run `kmad_connection_check` and then `kmad_draft_list` to confirm the role, project, and current context. Compare the project in Core's Windows UI. A listed tool, registered participant, successful transport start, or old snapshot alone does not prove a current connection. Restart the actual client only for diagnosed stale bridge or migration cases. Secret fields and ordinary conversation are separate.

<!-- kmad-connection-summary:end -->

<!-- kmad-local:start -->
## Local stdio

Check for existing MCP settings before editing the actual client's configuration. Codex and ChatGPT Work on the same Codex host can share bridge launch settings; confirm each participant separately. Read the existing nonsecret launch information from Core's Connection UI, including the exact installation and launcher. Use the client form that launches a local process on the Operator's Windows PC, with the saved installation's existing command and arguments. Keep one role per conversation and use the common `per-call-role-code-v1` contract. Do not infer the participant from the tool name or try another project's credentials.

<!-- kmad-local/registration:start -->
### Register and verify a local participant

Open Connection → intended role → AI connection settings. Use the existing participant's settings if already registered. Otherwise, the Operator reviews the intended role, use, and connection method and confirms registration. Pass the specific credential instructions only to the intended AI conversation for this local method. Use the provided `contextRef`, `expectedRole`, and role code together in `auth` on every protected call, without echoing the code. Check `tools/list`, `kmad_connection_check`, and `kmad_draft_list`. On a fresh conversation use the same participant when the role and scope remain unchanged.

**Windows Preview.** Start Core from its ordinary shortcut, select the project, and get the connection settings from Core. The server name begins with `kmad-common-preview-`. Core keeps its state under `.kmad-core-preview` in the Windows-resolved user profile. For a packaged AI client, use the executable and session path shown by Core. Git is unnecessary for startup, first connection, and ordinary project work. To run Source Scan against a Git repository, obtain and extract the [approved PortableGit release](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.1), then select `mingw64/bin/git.exe` from Project → **Select the approved PortableGit…**. After a supported update, select the new executable there. Existing Git installations and PATH are left alone.

For local stdio, keep MCP launch settings separate from the per-call role credential. Paste the credential instructions once into the intended conversation for the selected AI and role. Use that input for protected calls after the Operator selects a Project, even if the clipboard has changed. NO_PROJECT is not yet a verified connection to that Project. If the conversation was summarized or lost and the credential is actually unavailable there, explain the reason and ask the Operator to supply it again once to the intended conversation. Verify revocation or a target change separately. Keep credentials out of replies, logs and evidence. For HTTPS, the Operator uses the dedicated secret field.

<!-- kmad-local/registration:end --><!-- kmad-local:end -->

<!-- kmad-tunnel:start -->
## Tunnel setup and use

Under the intended role's AI connection settings choose Remote MCP, then Tunnel. The Operator verifies the scope, stores the Tunnel key through the designated settings field, and chooses whether Core should restore the Tunnel on startup. Reuse a valid saved key and setting. Start the Tunnel if stopped, and wait for Remote ready. Select the client-side stdio adapter for the exact Tunnel environment, then verify role, project, and current work from an authenticated response. A started Tunnel and a successful AI response are separate. Stop or change automatic startup in the Tunnel controls. Routine recovery does not require a new key, new Tunnel, or new participant.

<!-- kmad-tunnel:end -->

<!-- kmad-https:start -->
## Shared HTTPS

Choose Remote MCP → HTTPS in the role's individual connection settings. The Operator verifies the shared environment, scope, endpoint, and participant binding. A saved setting with the wrong endpoint, role, or scope does not authorize fallback to another endpoint. Check the actual provider's Streamable HTTP support and secret-header settings. Starting shared HTTPS is distinct from verifying the participant's live response.

<!-- kmad-https/serve:start -->
### Save and start HTTPS

Verify Tailscale is installed on the intended PC, that the PC has joined the intended private tailnet, and that its hostname matches the endpoint for the intended role. Use Verify endpoint routing for the saved HTTPS endpoint in Core. If the result is `same`, reuse it. If the result is `absent` and the endpoint is unambiguous, choose Copy Serve command to get the verified single line. Stop on `conflict`, `unsupported`, a changed binding or unrelated route, or multiple possible endpoints. Core leaves Serve configuration to the Operator. Keep Funnel disabled. After any setup, reread the endpoint status, verify the shared startup setting, and check role and Project with a fresh response from the intended AI.

<!-- kmad-https/serve:end -->

<!-- kmad-https/credentials:start -->
### Supply HTTPS credentials

For Muse, say “Help me create a custom connector for project ‘〈project name〉’ and role ‘〈role〉’ over HTTPS within a private tailnet using remote MCP (Streamable HTTP). Help me verify the endpoint and find the dedicated credential field. I will enter the credential in that field.” Enter the credential in the dedicated field, such as API key. Keep it out of conversations, screenshots, and URLs.

The Operator copies the HTTPS credential into the provider's secret field as instructed by Core. Do not paste it into the conversation or a URL. Protected HTTPS calls use the provider-supplied secret header and do not add a local `auth` argument. Preserve the role and shared scope chosen by the Operator. With an existing valid participant and endpoint, reuse the saved binding. Verify the actual response from that client.

<!-- kmad-https/credentials:end --><!-- kmad-https:end -->

<!-- kmad-verification:start -->
## Verify the live connection

Read a fresh `tools/list`, then make `kmad_connection_check` and `kmad_draft_list` on this connection. Verify the reported role, selected project, current outcome, and fresh `expected` against the Operator's intended target. Read the assigned Work by its exact reference when present. If Core reports no selected project, the Operator opens the intended project and the AI repeats these read checks. A nonsecret guide, menu state, cached tool list, or configuration file alone does not establish authenticated access.

<!-- kmad-verification:end -->

<!-- kmad-recovery:start -->
## Recover an interrupted connection

Preserve the work and identify the actual client and connection method. First check what Core window, project, role, and route were intended. Verify the service readiness where applicable and obtain fresh tool and authenticated responses. Do not repeat writes after an unknown result; read their status first. Reuse a valid route, participant, and credential. Apply the transport and stale recovery sections for the observed fault.

Stopping or revoking a connection in Core, removing that MCP registration from the AI app, and closing the Core or AI app are separate actions. Choose the one needed for the task and keep other installations and connections intact. If setup displays a verified previous location, reinstall there to keep the installation identity and user state.

<!-- kmad-recovery/transport:start -->
### Diagnose transport failures

If the tools are missing, confirm that the intended client loaded the expected connector or local launcher. If the local bridge is stale after a Core switch, select the correct Core project and refresh the actual client bridge. If a diagnosed stale stdio process remains in Codex or ChatGPT Work on Windows, save the conversation, exit the desktop app using Ctrl+Q, reopen it and the same conversation, and verify the response. Closing the window alone may leave the process running. For a Tunnel or shared HTTPS failure, check the actual service and binding first. A 502 alone does not identify the cause. Ask the Operator before starting a shared service, then verify the saved route and the live AI response.

<!-- kmad-recovery/transport:end -->

<!-- kmad-recovery/stale:start -->
### Recover from stale context

On stale `expected`, reread the latest project and work before retrying the operation. For stale guide digest, reread the index in the same language and request the child using the new digest. For stale role or route, verify the current registration or target in Core and use the existing authorized connection again. Stop when role, Project, outcome, or requested Work differs. If authorization has been revoked, ask the Operator to resolve the role; normal reconnection does not issue a new credential.

<!-- kmad-recovery/stale:end --><!-- kmad-recovery:end -->

<!-- kmad-source-setup:start -->
## Prepare a source checkout

For a source checkout use the repository's supported Python and Electron environment and installed dependency setup. Open the correct Core instance using its Windows startup shortcut. If the app reports SETUP_REQUIRED, verify the intended installation and whether another window already owns it. Preserve registration, project files and adjacent .data, and the original runtime. Use the nonsecret launch information in Core after startup, and verify the actual tools from the intended client.

<!-- kmad-source-setup:end -->

<!-- kmad-assisting:start -->
## Help another AI connect

The assisting AI reads the current connection guide from its index and follows child sections with `expectedContentDigest`. Confirm the intended AI's own settings, what it can read, and what the Operator sees. For an AI without file access, obtain the intro from the existing Core copy route and hand it over. Ask for only the needed section and digest. Authentication, role details, or secret-field operations use the designated routes and remain the Operator's decision.

<!-- kmad-assisting:end -->

<!-- kmad-roles:start -->
## Roles and authority

Strategy coordinates the outcome and work, Author prepares and submits work, and Reviewer gives independent judgments. The Operator confirms registration, adoption, FIX, approvals, and COMPLETE in the product UI. Read current work and participant status under the exact assigned role. Withdrawal, revocation, migration and replacement are separate actions and do not follow from switching display language or reopening a conversation.

<!-- kmad-roles:end -->

<!-- kmad-handoff:start -->
## Resume from another conversation

Use the existing participant and route where still authorized. Open the new conversation's handoff instructions under the intended role in Core, then include a concise summary and exact current Work and candidate references. Verify the connection in the receiving conversation. Confirm the actual author/reviewer role and avoid simultaneous writes against old targets.

<!-- kmad-handoff/new-chat:start -->
### Prepare a new-chat handoff

Use the current project, same participant and exact Work reference. Include observations, pending checks, declined or unconfirmed decisions, and next actor. Keep nonsecret summary separate from credential delivery. After a fresh `tools/list` and authenticated check, compare project, role, current work, and selected outcome with the Operator. Stop and ask when these differ.

<!-- kmad-handoff/new-chat:end --><!-- kmad-handoff:end -->

<!-- kmad-index-data:start -->
[{"id":"index","parentId":null,"title":"Connect to K-MAD","summary":"Start before connecting and choose the next action."},{"id":"capability","parentId":"index","title":"Choose a connection method","summary":"Confirm the client's capabilities and actual screen."},{"id":"roles","parentId":"index","title":"Roles and authority","summary":"Reuse the correct role and distinguish workflow from decisions."},{"id":"connection-summary","parentId":"index","title":"Connection and recovery summary","summary":"Use a fresh tool inventory and an authenticated response."},{"id":"local","parentId":"index","title":"Local stdio","summary":"Set up or reuse the local bridge from Core."},{"id":"local/registration","parentId":"local","title":"Register and verify a local participant","summary":"Obtain Operator consent and pass credentials on the designated route."},{"id":"tunnel","parentId":"index","title":"Tunnel setup and use","summary":"Start the approved Tunnel and confirm the actual client response."},{"id":"https","parentId":"index","title":"Shared HTTPS","summary":"Use the intended Streamable HTTP client and selected HTTPS environment."},{"id":"https/serve","parentId":"https","title":"Save and start HTTPS","summary":"Check the saved route and shared service state."},{"id":"https/credentials","parentId":"https","title":"Supply HTTPS credentials","summary":"Use the provider's designated secret field."},{"id":"verification","parentId":"index","title":"Verify the live connection","summary":"Check the actual tools, role, project, and work."},{"id":"recovery","parentId":"index","title":"Recover an interrupted connection","summary":"Check the failing layer before retrying."},{"id":"recovery/stale","parentId":"recovery","title":"Recover from stale context","summary":"Refresh the exact reference or route as indicated by the error."},{"id":"recovery/transport","parentId":"recovery","title":"Diagnose transport failures","summary":"Separate client, bridge, and shared service state."},{"id":"handoff","parentId":"index","title":"Resume from another conversation","summary":"Preserve the current project, role, and exact work."},{"id":"handoff/new-chat","parentId":"handoff","title":"Prepare a new-chat handoff","summary":"Send the requested scope, exact references, and recovery point."},{"id":"source-setup","parentId":"index","title":"Prepare a source checkout","summary":"Check prerequisites for a source installation."},{"id":"assisting","parentId":"index","title":"Help another AI connect","summary":"Read the current guide and give the next meaningful step."}]
<!-- kmad-index-data:end -->
