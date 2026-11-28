# <Client> VAO client folder

Copy this folder for each new client. It holds only what belongs to this client. The product code is in
`/Users/ilham/Runway/Work/al-maharat-vao/vao`.

- `client/client.md`: who the client is, who decides what, consent, IP position, language and name.
- `client/deploy-notes.md`: host names, region, server, DNS, backup target, non-secret env values.
  Secrets (`.env`) are on the server only, never here.
- `plans/`: the client's scope and architecture documents.
- `progress/`: daily notes, next steps, known bugs for this deployment.
