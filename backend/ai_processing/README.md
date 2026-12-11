# Phase 6 face processing

## Runtime setup

Face detection and grouping run locally on the Django host. There is no Celery,
Redis, external inference service, or guest face-search API in this phase.
`backend/.env.example` is a template and is not loaded by Django; copy it to
`backend/.env` and keep generated secrets in that local file.

From `backend` on Windows:

1. Install the updated requirements with
   `.venv\Scripts\python.exe -m pip install -r requirements.txt`.
2. Generate an encryption key with
   `.venv\Scripts\python.exe manage.py generate_ai_embedding_key`. Put its output
   in `AI_EMBEDDING_ENCRYPTION_KEY` in the backend `.env`. Keep this key outside
   the database and back it up securely; losing it makes stored face features
   unreadable.
3. Run
   `.venv\Scripts\python.exe manage.py download_face_models`. The command fetches
   pinned ONNX files, verifies their SHA-256 digests, and stores the model
   license texts under `AI_MODELS_DIR\licenses`.
4. Apply migrations with
   `.venv\Scripts\python.exe manage.py migrate`.
5. Start the API and, in a separate terminal, run
   `.venv\Scripts\python.exe manage.py run_face_worker`.

The worker is a single-process, database-backed queue. It claims jobs
atomically, reports per-image failures, and re-queues interrupted work after a
restart. Do not run multiple workers against this queue. `--once` processes at
most one queued job for smoke checks. The long-running worker performs
retention cleanup every 24 hours; deployments that do not keep it running
should schedule `manage.py purge_expired_face_data` daily.

## Model provenance and licenses

The downloader pins OpenCV's Hugging Face model snapshots:

- YuNet detection, MIT: snapshot
  `3cc26e7f1014a5ee5d74a42acee58bafc9d0a310`,
  [`opencv/face_detection_yunet`](https://huggingface.co/opencv/face_detection_yunet),
  model card and source license:
  [OpenCV Zoo YuNet README](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/README.md).
- SFace feature extraction, Apache-2.0: snapshot
  `3d7082438a6e4551e840c9b2bb60b71e8da4b524`,
  [`opencv/face_recognition_sface`](https://huggingface.co/opencv/face_recognition_sface),
  model card and source license:
  [OpenCV Zoo SFace README](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/README.md).

The exact model files are checksum-verified by
`ai_processing/management/commands/download_face_models.py`; the corresponding
license texts are kept with the downloaded files. Model scores in project
readmes are not a guarantee of accuracy on wedding photographs. Review group
results manually and calibrate the configurable similarity threshold against
representative, consented local samples before production use.

## Consent, privacy, and retention

Processing is off by default for each event and requires an authorized
photographer/owner/manager to record the versioned event attestation. The
attestation is not inferred from `allow_ai_people`, which only controls guest
gallery visibility. Withdrawing it disables processing and removes encrypted
features, face assignments, and groups immediately. Uploads of videos are not
queued for face processing.

Embeddings are encrypted with Fernet before database writes and are never
included in serializers or Django Admin. The retained legacy JSON embedding
table is migrated through an encryption step; if it contains rows and the
encryption key is absent or invalid, migration fails rather than copying raw
features or dropping them.

The 90-day default is measured from gallery expiry; if no gallery expiry is
configured, it uses the event date, falling back to the latest completed AI job
when the event has no date. A deployment must keep the worker alive or schedule
the cleanup command for this retention rule to run on time.

For India, this attestation is only an engineering safeguard, not legal advice
or a claim of compliance. Obtain Indian legal review for applicable notice,
authorization, minors, retention, data-principal requests, and processor
obligations before production use.

## API and guest boundary

Photographer endpoints are under `/api/events/{event_id}/face-processing/` and
`/api/events/{event_id}/people/`; all resolve events through active studio
membership and return 404 for another tenant. Face previews are authenticated
and private. The guest gallery exposes confirmed, visible people only when
active consent and the event's People setting are enabled. Guest access is
required; the API does not expose face detections, embeddings, or private group
IDs.

The public gallery People tab returns one cropped cover face per person group.
Selecting a person still loads all of that group's published photos:

- `GET /api/events/public/{public_token}/people/`: paginated visible people.
- `GET /api/events/public/{public_token}/people/{group_token}/cover/`: the
  group's cropped cover face.
- `GET /api/events/public/{public_token}/people/{group_token}/photos/`:
  paginated published photos for that person.

The photographer People workspace uses the following event-scoped endpoints:

- `GET /people/`: paginated group list (`page`, `page_size` up to 100), with
  `search`, `status=confirmed|review|hidden`, and
  `ordering=name|photo_count|created|updated` filters and overview counts.
- `GET /people/{group_id}/`: group summary; `GET
  /people/{group_id}/photos/`: paginated photos and non-sensitive face
  assignments; `GET /people/photos/{photo_id}/`: private photo inspection.
- `GET /people/unassigned/`: paginated faces not assigned to a group.
- `POST /people/assign/`: assign selected unassigned face IDs to a group or
  create a new group; `POST /people/bulk/`: confirm, mark for review, hide, or
  restore selected groups.
- Existing PATCH group, face move/remove, merge, and split endpoints remain
  available. Corrections are event-scoped, transactional where multiple
  records change, and recorded in `PersonGroupAuditLog`.

The dashboard frontend runs from `frontend` with `npm run dev`; the Django API
and face worker still run separately as described above.
