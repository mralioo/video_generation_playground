# intake/ — source material to start from

Copy the images and video clips you want to work with into a batch folder, e.g. `intake/batch1/`.
Mounted **read-only** into studio-api at `/intake` (override with `INTAKE_DIR` in `.env`).
In the app: **Bin → Intake** → pick the batch → tick files → **Import selected** (optionally *Analyse with the crew*).
Files are copied into the project; re-importing the same file is skipped.

## Telling the agents where it comes from and what it is for

Any combination of these (notes are merged; the manifest's source wins over a sidecar's):

1. **`manifest.csv`** (or `manifest.json` / `manifest.yaml`) in the batch folder:

   ```csv
   file,title,source,notes,role,rights
   harbour_1962.jpg,Harbour at dawn,"City Archive, ref. 44-12",Opening image — slow push-in,b-roll,CC BY 4.0
   interview.mp4,Founder interview,Own footage,"Use 0:42–0:58 only, the rest is off-topic",interview,owned
   ```

2. **Sidecar notes** next to a file: `harbour_1962.jpg.md`, `harbour_1962.jpg.txt`, `harbour_1962.md` or `.txt`.
   A line `source: …` (or `credit:` / `url:`) becomes the source; the rest are notes.

3. **Batch notes**: `SOURCES.md`, `README.md` or `NOTES.md` in the batch folder apply to every file in it.

The asset analyst agent looks at each image / clip (video as a contact sheet), combines it with your
source + notes and saves: summary, subjects, mood, shot type, quality 1–5, issues, usable time ranges,
suggested uses, a rights note and tags. The director and scriptwriter use that analysis.
Nothing in this folder is committed to git (except this README).
