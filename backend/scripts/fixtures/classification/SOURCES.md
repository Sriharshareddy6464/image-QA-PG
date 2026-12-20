# Classification fixture sources

Representative test images used by `scripts/check_classification.py` and the
candidate-model benchmark in `docs/visual-classification-evaluation.md`.
All images are downscaled copies (long edge <= 640 px) except the synthetic
document page.

| File | Subject | Author / origin | License | Source |
| --- | --- | --- | --- | --- |
| `photo_indoor_living_room.jpg` | Interior living-room furniture display | Vyacheslav Argenberg | CC BY 4.0 | https://upload.wikimedia.org/wikipedia/commons/0/02/IKEA_store%2C_Interior_design%2C_Living_room%2C_Rostov-on-Don%2C_Russia.jpg |
| `photo_architecture_taj_mahal.jpg` | Taj Mahal exterior at day | Yann; edited by King of Hearts | CC BY-SA 3.0 | https://upload.wikimedia.org/wikipedia/commons/7/74/Taj_Mahal%2C_Agra%2C_India_edit2.jpg |
| `photo_landscape_matterhorn.jpg` | Alpine mountain landscape (Matterhorn) | Haw777 | CC0 | https://commons.wikimedia.org/wiki/File:Matterhorn_2026-07-13.jpg |
| `photo_night_chateau_frontenac.jpg` | Illuminated chateau exterior at night | Wikimedia Commons contributor (CC0) | CC0 | https://commons.wikimedia.org/wiki/File:Chateau_Frontenac_illuminated_at_night_in_Quebec_City.jpg |
| `photo_person_portrait.jpg` | Portrait photograph of one woman | Dmitry Makeev | CC BY-SA 4.0 | https://upload.wikimedia.org/wikipedia/commons/9/92/Russia._portrait_of_a_woman_with_dark_hair.jpg |
| `illustration_landscape_painting.jpg` | Painted landscape (not a photograph) | Lars Hertervig (1830-1902), Stavanger kunstmuseum | Public domain | https://upload.wikimedia.org/wikipedia/commons/d/d2/Lars_Hertervig_-_Landskap_-_Stavanger_kunstmuseum_-_SG.0296.jpg |
| `document_text_page.png` | Synthetic printed text page with heading and table | Deterministic OpenCV render (repository fixture) | Repository fixture | Generated locally; no third-party source |

Attribution for CC BY / CC BY-SA images is retained here as required by the
licenses. The images are used only as offline regression fixtures.
