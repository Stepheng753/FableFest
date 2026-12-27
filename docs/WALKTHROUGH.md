# Walkthrough: a 10-second film (script, 3 images, 2 videos, music)

Story: a girl bear yells at a boy bear, the boy bear cries, the girl bear says sorry.
Cost for the run below: about $0.88 on a Google key with billing enabled (see the cost tracker, top right).

## 0. One-time setup
1. Google key on a **paid tier** (image, video and music are not available on the free tier). Put it in `config/credentials/llm.json`:
   `provider: gemini`, `api_key`, `model: gemini-3.8-flash`, `image_model: gemini-nano-banana-3`, `video_model: gemini-omni-1.2-flash`, `music_model: lyria-3-clip-preview`, `video_resolution: 720p` (use `360p` to test at about a third of the cost).
2. Optional spending cap: `config/pricing.json` -> `{ "budget_usd": 5 }`. Paid calls are refused once a project's estimated spend reaches it.
3. `./scripts/system.sh --dev`, open http://127.0.0.1:5173.

## 1. Project and memory
Landing page -> **Create your own workflow**, name it. Open **Project memory** and paste the style, the exact look of both bears, the setting, the 3 story beats, the tone and the music mood. The agent reads it on every message.

## 2. Script (it drives the shots)
Chat: `Write the script for the story in my project memory with exactly 2 shots, using "### Shot 1" and "### Shot 2" sections. Each section has Visual, Action, Dialogue (spoken lines in quotes) and Audio lines. Shot 1: she yells "You broke my favorite acorn!", he flinches, she storms off and he cries. Shot 2: he sits crying, she returns, kneels, says "I'm sorry, I shouldn't have yelled" and hugs him.`
Each `### Shot N` section becomes Shot N's prompt. Edit the script in the markdown editor (Episodes folder, **Edit**) and the shot prompts update on save.

## 3. Character sheets, then scenes (Nano Banana 3)
Characters: one full-body image per bear in `Characters/` (1:1). Scenes: 3 images in `Scenes/` (16:9) named scene1_yelling, scene2_crying, scene3_sorry, passing both character sheets as reference_images.

## 4. Music (Lyria)
`Generate music named bear_theme: ...` -> `Audio/bear_theme.mp3`.

## 5. Build the shots
`Build the 2 shots from my script with end_frames true, 5 seconds each: shot 1 from scene1_yelling to scene2_crying, shot 2 from scene2_crying to scene3_sorry.` Canvas: Image 1 -> Shot 1 -> Image 2 -> Shot 2 -> Image 3, Music and Stitch Film.

## 6. Render
Provider **Gemini**, **Run**, approve the estimate. Or use **Render this shot** on one Shot node to redo only that shot (the film is re-stitched). Open any image or clip in the asset manager to see its prompt; images and music can be edited and regenerated there.

## Details: render and stitch
1. Provider dropdown: **Gemini**. Tick **Stitch film**. Pick **bear_theme** in the music dropdown.
2. **Run**. The panel shows the estimate (for example "2 shots, about 10s of 720p video, about $0.70") and waits for **Approve and render**.
3. About 40 s later: `Films/<project>_shot01.mp4`, `_shot02.mp4` and `_film.mp4` (clips joined, music mixed quietly under the clips' own speech and sound).

## 7. Costs
The 💲 badge in the top bar opens the per-layer tracker: Chat agent (LLM), Images, Video, Music, Comfy Cloud, with calls, usage and estimated dollars. Rates are Google list prices (override in `config/pricing.json`).
