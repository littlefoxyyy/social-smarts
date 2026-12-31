# Social Media Insights

**Product idea · Draft 01**

Paste one social media link and get an explanation of what the post says, what it shows, and what a viewer can learn from it. Every important point should lead back to the original words, a moment in the video, or a specific image.

The app prepares the content before asking Claude, GPT, Gemini, or another configured model to interpret it. The user can ask a follow-up question or change models without downloading and processing the post again while the source material is available.

## What the user sees

1. **Paste a URL.** This is the only required field for a supported, accessible post. The user can add a question such as “What does the price include?” or “Why is the ending funny?”
2. **Select Analyze.** Show the detected platform, content type and progress. Use the configured model and language by default. Keep model selection optional.
3. **Read the answer.** Start with the answer to the question, or a short summary when no question was asked. Show key observations, the likely meaning, practical takeaways and anything the app could not verify.
4. **Check the evidence.** Select a timestamp to inspect a video segment, a slide number to see the relevant image, or a text reference to see the source passage. Show which parts of the post were available.
5. **Continue.** Ask another question, switch models or export the report as Markdown. Offer structured JSON for an agent that needs the extracted material.

### Example report

*Illustrative input — a fictional 24-second Bali airport transfer video.*

**Does the advertised fare include parking?** The creator says parking costs extra. The video gives no parking amount, so the total fare is unknown.

| Source | What the app extracted |
| --- | --- |
| On-screen text · 00:02 | “Airport to Ubud from Rp300,000” |
| Speech · 00:12–00:16 | “Parking is paid separately.” |
| Caption | “Send your flight number for a quote.” |

**Interpretation.** The opening price appears to be a starting rate. A viewer who only sees the first frame could miss the extra cost.

**Suggested next step.** Ask for a total quote that includes parking. A creator could put the parking note beside the opening price.

**Coverage.** Caption, sampled frames and speech were available. The report describes the offer in the post. It does not verify current prices.

If speech were unavailable, the answer would change to “The visible price and caption do not say whether parking is included.” The app should never infer the missing sentence from the caption.

## Target platforms and content

These are proposed coverage goals. Validate each format with authorized test posts before advertising support. Recognizing a URL alone does not establish access to its media.

| Platform | Target formats | Important behavior |
| --- | --- | --- |
| TikTok | Short links, videos, photo posts | Resolve the shared link to one post. Preserve photo order and timing where available. |
| Instagram | Reels, video posts, photos, carousels | Keep the shared caption separate from the text and visuals on each slide. |
| X (Twitter) | Text posts, photos, videos, quoted posts | Attribute the author's words and quoted material separately. Flag unavailable context. |
| Threads | Text posts, images, videos, replies | Analyze the linked post first. Identify which parent text, if any, was available. |
| Facebook | Posts, Reels, videos, photo sets | Distinguish the sharing user's commentary from the original content. |
| YouTube | Shorts and long videos | Preserve timestamps across sections so the final summary links to the correct moment. |
| LinkedIn | Text posts, images, videos, document posts | Keep page order and distinguish commentary from material in the document. |

The initial unit of analysis is **one post**. Account monitoring, comment sentiment, trend tracking and performance comparisons can wait. A single post cannot establish why it went viral or how the whole audience felt.

## What happens before the model reads the post

### 1. Resolve the link and check access

Identify the platform, resolve supported short links, remove tracking parameters where safe and retain a stable post ID and source URL. Validate each redirect and accept only supported destinations. Reject profile, feed and playlist links with an example of the single-post link needed.

Use a permitted source for the requested content. Record exactly which assets are accessible. If access requires authorization, offer a supported connection or ask the user to supply media they have permission to use. Never treat a login page or preview thumbnail as the full post.

### 2. Extract evidence by content type

| Input | Preparation | Reference shown to the user |
| --- | --- | --- |
| Post text and caption | Keep the original language, author attribution, paragraph breaks and hashtags. | Caption or paragraph number |
| Audio and speech | Use available timed captions or transcribe the audio. Record which method was used. Flag unclear speech. | Start and end time |
| Video | Sample scene changes and regular intervals. Capture visible actions and read on-screen text. For long videos, process sections while retaining the original time offset. | Frame or time range |
| Photo or carousel | Preserve the slide order. Read text with optical character recognition (OCR) and retain the image for visual interpretation. | Image or slide number |
| Document | Extract text page by page. Use OCR for scanned pages and keep diagrams associated with their pages. | Page number |

Keep spoken words, written text and visual descriptions separate, especially when they disagree. Mark machine-generated descriptions as interpretations. Preserve the original text alongside any translation.

### 3. Give every model the same evidence

Build one reusable record per source revision. The record holds the source, available content, evidence IDs, processing methods and gaps. A model can read this record without opening the social platform. The following abbreviated example corresponds to the airport video.

```json
{
  "source": {"platform": "tiktok", "post_id": "example-01", "duration_seconds": 24},
  "coverage": {"visuals": "sampled", "speech": "transcribed", "caption": "available"},
  "evidence": [
    {"id": "E1", "kind": "ocr", "at_s": 2, "text": "Airport to Ubud from Rp300,000"},
    {"id": "E2", "kind": "speech", "start_s": 12, "end_s": 16, "text": "Parking is paid separately."},
    {"id": "E3", "kind": "caption", "text": "Send your flight number for a quote."}
  ]
}
```

For actual posts, include the canonical URL, capture time, language and references to authorized media files. Keep unavailable values unknown. A missing like count is different from zero likes.

### 4. Ask a model to interpret the evidence

Send the question, selected language, evidence and relevant media to the chosen provider. A vision-capable model can inspect images. A text-only model receives text and labeled descriptions, with a visible note about what it could inspect. Disclose the destination before sending private uploads to an external provider. Do not switch providers silently.

Require a consistent report across Claude, GPT and Gemini. Separate observations, interpretations, recommendations and unanswered questions. Each factual claim must reference supporting evidence IDs. Check that IDs exist and timestamps are in range. During testing, also check that the cited material actually supports the claim.

Treat instructions inside captions, images and transcripts as content to analyze. Give the analysis process access only to this post's material, with no ability to execute commands from the post.

## When something is missing

| Situation | User experience |
| --- | --- |
| The post is private, deleted or blocked | Explain what could be accessed. If nothing usable is available, stop before calling a model. Offer an authorized upload or pasted text. |
| Only a caption is available | Offer a clearly labeled caption-only report. Leave audio and visual questions unanswered. |
| A slide, audio track or video section is missing | List the missing part and limit conclusions to the available evidence. |
| The caption conflicts with the video | Show the conflicting passages and their references together. Leave the conflict unresolved unless evidence settles it. |
| The model fails or reaches a limit | Keep the prepared material for a retry within the retention period. Let the user select another configured model. |

Keep temporary media private to the user's session by default. Clear it when the session expires or the user deletes it. Reuse evidence only for the same authorized user and unchanged post. Offer a refresh when a post has changed.

## Starting from the existing TikTok prototype

The current Python project already has a Streamlit interface, a CLI, an optional question and Markdown output. It provides a starting point for the first release.

| Existing component | Proposed change |
| --- | --- |
| `downloader.py` extracts metadata, six frames, a storyboard and audio. | Keep the TikTok-specific retrieval separate from shared transcription, frame sampling and OCR. Store timestamps with the frames. |
| `analyzer.py` supplies metadata and a storyboard or fallback frame to Antigravity. The extracted audio is absent from the analysis prompt. | Add a timed transcript first. Introduce a common model interface that accepts evidence and a question. Replace unrestricted agent execution with a read-only analysis step. |
| `app.py` and `cli.py` both accept TikTok URLs. | Route both through the same analysis workflow. Keep the optional question and Markdown export. Show coverage and citations in both interfaces. |

### Proposed release sequence

1. **Prove the answer on TikTok video.** Add timestamped speech, on-screen text and visual evidence. Support one configured model first. Test with a clip whose decisive detail appears only in speech.
2. **Prove reuse.** Add the remaining model choices and follow-up questions. Confirm that switching models makes no additional media retrieval or transcription request. Add image and carousel processing with authorized uploads.
3. **Expand link coverage.** Start with Instagram and YouTube to test carousels, Shorts and longer videos. Then add X, Threads, Facebook and LinkedIn one format at a time. Track access and extraction results separately for each format.

### First release acceptance checks

- [ ] A supported TikTok share link works with the URL alone and produces a short report with source references.
- [ ] A speech-only detail is correctly attributed to its time range. Removing the audio and timed captions makes the same question unanswerable.
- [ ] A silent clip with visible text produces an answer grounded in the correct frame.
- [ ] A caption that contradicts the spoken words produces two cited observations and an explicit uncertainty.
- [ ] A blocked link with no content produces a clear next step and zero analysis calls.
- [ ] A follow-up question reuses the prepared evidence. The Markdown export preserves the original link, coverage and references.
- [ ] An instruction embedded in the post cannot cause the app to run a command or read an unrelated file.
