# context/ — the project the video is about

Put (or symlink / bind-mount) the folder of the project you are making the trailer for here, for example
`context/my-project/`. It is mounted **read-only** into studio-api at `/context`; point elsewhere with
`CONTEXT_DIR=/path/to/project` in `.env`.

In the app: **Story → Project context** → pick the folder → **Understand the project**. The context analyst
agent reads READMEs, docs, notes, pitch text and code comments (largest/most relevant first, in pages) and writes:

- a plain-language description, what's done so far, key facts, audience, tone, open questions
- the brief fields that are still empty

Everything it writes is editable, and a checkpoint is saved before and after the run.
Nothing in this folder is committed to git (except this README).
