# Face test images (public domain)

Used only by tests and the demo screenshots for family face recognition (`docs/vision/design.md`).
All are official NASA photographs, in the **public domain** as works of the US federal government,
downloaded from Wikimedia Commons on 2 December 2026 and resized to at most 640 px.

| File | Who | Source |
|---|---|---|
| `sunita-williams-1.jpg` | Sunita Williams (NASA portrait) | https://commons.wikimedia.org/wiki/File:Sunita_Williams.jpg |
| `sunita-williams-2.jpg` | Sunita Williams (2018 portrait, cropped) | https://commons.wikimedia.org/wiki/File:Sunita_Williams_in_2018_(cropped).jpg |
| `raja-chari.jpg` | Raja Chari (NASA official portrait) | https://commons.wikimedia.org/wiki/File:Raja_Chari_official_portrait.jpg |
| `kalpana-chawla.jpg` | Kalpana Chawla (NASA portrait) | https://commons.wikimedia.org/wiki/File:Kalpana_Chawla,_NASA_photo_portrait_in_orange_suit.jpg |
| `two-people.jpg` | Sunita Williams and Barry Wilmore (Boeing CFT crew portrait) | https://commons.wikimedia.org/wiki/File:Boeing_CFT_Crew_Portrait-Sunita_Williams_and_Barry_Wilmore_(KSC-20240404-PH-NAS01_0001).jpg |

`reference.json` holds what the Python reference pipeline (`ml/vision/`, OpenCV + onnxruntime)
finds in these images: boxes, landmarks and embeddings. The browser pipeline is tested against it.
