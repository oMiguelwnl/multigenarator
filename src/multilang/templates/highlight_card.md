# Reading highlights and personal word lists

## Front Template

```html
<div lang="en" class="highlight-card">
  <div class="hl-word">{{Word}}</div>
  {{#IPA}}<div class="hl-ipa">{{IPA}}</div>{{/IPA}}
  <div class="hl-audio">
    {{#word_audio}}<span class="hl-word-play" title="Word">{{word_audio}}</span>{{/word_audio}}
    {{#sentence_audio}}<span class="hl-sentence-play" title="Sentence">{{sentence_audio}}</span>{{/sentence_audio}}
  </div>
  <div class="hl-example">{{Example Sentence}}</div>
</div>
```

## Back Template

```html
<div lang="en" class="highlight-card hl-back">
  {{FrontSide}}
  <hr id="answer">
  <div class="hl-meaning">{{Definition}}</div>
  {{#Image}}<div class="hl-image">{{Image}}</div>{{/Image}}
</div>
```

## Styling (CSS)

```css
body.card, body {
  background: #0d1113;
  margin: 0;
  padding: 16px;
  overflow-x: hidden;
  overflow-y: auto;
}
.highlight-card {
  --accent: #6ac77b;
  box-sizing: border-box;
  width: 100%;
  max-width: 538px;
  margin: 0 auto;
  padding: 32px clamp(16px, 6vw, 38px) 35px;
  color: #f2f4f7;
  background: #191d23;
  border: 1px solid #343b45;
  border-radius: 20px;
  box-shadow: 0 14px 38px #0003;
  text-align: center;
  font: 21px/1.5 Georgia, serif;
  overflow-wrap: anywhere;
  text-wrap: balance;
}
.hl-back .highlight-card {
  padding: 0;
  border: 0;
  box-shadow: none;
}
.hl-word { color: var(--accent); font-size: 44px; font-weight: bold; line-height: 1.12; }
.hl-ipa { font: 18px/1.45 "Segoe UI", sans-serif; color: #aab1bc; margin-top: 6px; }
.hl-audio { display: flex; justify-content: center; gap: 12px; margin: 20px 0 23px; }
.hl-audio span { display: flex; }
.hl-audio .replay-button {
  position: relative;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  margin: 0;
  padding: 0;
  min-width: 80px;
  height: 32px;
  border: 1px solid #3a6247;
  border-radius: 30px;
  background: #202e26 !important;
  background-color: #202e26 !important;
  color: #b9e9bf;
  text-decoration: none;
  font: 600 13px "Segoe UI", sans-serif;
}
.hl-audio .replay-button svg { display: none; }
.hl-audio .replay-button::before {
  content: "";
  border: 5px solid transparent;
  border-left: 8px solid #74d389;
  border-right: none;
}
.hl-word-play .replay-button::after { content: "Word"; }
.hl-sentence-play .replay-button::after { content: "Sentence"; }
.hl-audio .replay-button:is(:hover, :focus-visible) { background: #2d4936 !important; border-color: #70bb83; }
.hl-example { font-size: 23px; color: #b8c7d9; font-style: italic; }
.hl-target { text-decoration: underline 2px var(--accent); text-underline-offset: 4px; text-decoration-skip-ink: none; }
.hl-back #answer { border: 0; height: 1px; background: #353d48; margin: 25px 5% 21px; }
.hl-meaning { font-size: 19px; line-height: 1.55; }
.hl-pos { font-size: 17px; color: #bcbec4; font-weight: bold; }
.hl-image img { max-width: 100%; max-height: 280px; border-radius: 12px; margin-top: 15px; }
@media (max-width: 460px) {
  .highlight-card { font-size: 18px; padding-block: 24px; }
  .hl-word { font-size: 38px; }
  .hl-ipa { font-size: 17px; }
  .hl-example { font-size: 20px; }
  .hl-meaning { font-size: 17px; }
  .hl-pos { font-size: 15px; }
}
```
