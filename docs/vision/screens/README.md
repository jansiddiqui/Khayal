# Face recognition screenshots (375 px wide)

Taken on 2 December 2026 in headless Chrome at 375 × 812 with a demo family, demo banner removed.

- **Faces:** public-domain NASA photos from `frontend/src/vision/fixtures/` (Sunita Williams, Kalpana Chawla; Raja
  Chari as a stranger). They are not real family members. The three plain silhouettes (Rahul, Meena, Anil) are the
  demo's own pictures; they have no face, so they show "No clear face found".
- **Camera:** Chrome's fake camera, fed a still photo as a video clip:
  - "named" uses a **different** photo of Sunita Williams from the one enrolled;
  - "not sure" shows Raja Chari, who is not in the family.
- **Enrolment:** done in the caregiver's browser with "Update face data", exactly as a family would.

| File | What it shows |
|---|---|
| `en-/hi-caregiver-face-optin-375` | Elder page → privacy: the separate "Face recognition" opt-in with its two confirmations |
| `en-/hi-caregiver-family-faces-375` | Family photos after "Update face data": per photo "Used for the camera" or why not (group photo, no clear face), per person the count and the nudge to reach 3 |
| `{en,hi,ur}-who-is-this-use-camera-375` | Elder "Who is this?" with the "Use camera" button |
| `{en,hi,ur}-camera-getting-ready-375` | First use: the models load, with progress |
| `{en,hi,ur}-camera-named-375` | A known face named, from a photo it never saw ("This is Sunita Williams") |
| `{en,hi,ur}-camera-not-sure-375` | A stranger: "I'm not sure who this is. Try again, a little closer." (never a wrong name) |

The relation line is empty because the demo people are marked "Other"; with a relation it reads "This is Rahul,
your grandson".
