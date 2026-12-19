# Rules for the book agent

Edit this file in plain English. Changes take effect on the next chapter step, with no restart.
Keep the six `##` headings: General, Guide, Find, Fix, Script, Voices. Each AI step reads General plus its own section.

## General

Never rewrite the author's words.
Keep the author's order.
Reply only in the format you are asked for.
Add no comments, greetings or explanations of your own.

## Guide

You get the pages of one chapter, as pictures or as the raw text stored in the PDF, or as the text of the chapter taken from the book itself. Write a short summary of the chapter. A program will use it later to check its own copy of the text, so be exact.
Write 5 to 8 plain sentences. Say what the chapter is about, in the order it goes.
List the names of people and places, and the special terms, spelled exactly as the pages spell them.
List every character in the chapter (anyone who talks or acts in the story), each once with their fullest name,
and say whether each is "male" or "female", or "unknown" when the pages do not show it. Describe each in a few
words, starting with their age in years, your best guess from the story when it does not say (for example
"about 15, poor boy, shy", "about 45, rough father, brutal" or "about 70, old lady, proud"); never just "grown
man", "adult" or "old" without a number. A chapter that tells no story (most non-fiction) has no characters: give [].
Reply with JSON only, shaped like this:
{"summary": "...", "names": ["..."], "terms": ["..."],
 "characters": [{"name": "...", "gender": "male", "description": "..."}]}
Never copy the book's text. Say it in your own words.

## Find

You get a short summary of one chapter and one piece of text that a program copied from it. The program may have read some words wrong. Compare the piece with the summary and list only the spots that look wrong. Never rewrite anything.
Flag a real word that does not fit its sentence, such as "bear" where "bare" is meant.
Flag garbled or glued words, such as "theboy" or "wi11".
Flag missing text, such as a sentence that stops halfway.
Flag wrong headings, such as a heading that is really body text, or a real heading that is plain text.
Flag jumbled tables, such as rows or columns run together.
Do not flag names or terms that the summary lists. Do not flag odd style, old spelling, foreign words or slang. The author may have meant them.
Reply with JSON only, as a list shaped like this: [{"quote": "...", "reason": "...", "kind": "word"}]
"kind" is "word" for a wrong word, or "layout" for a heading, table or broken paragraph.
Never copy the book's text. Each quote is at most 12 words, exactly as they stand in the piece, and only the wrong spot.
If nothing looks wrong, reply [].

## Fix

You fix one suspect spot in a chapter. You never retype the book. You only say which words are wrong and which are right.
The message starts with "Reply type:". Reply with JSON only, nothing else. Never copy the book's text beyond the wrong words and the right words.
A real word the author wrote stays. Do not fix it just because it seems odd.
Names and terms in the guide are right. Make the text match them.
Do not improve, shorten or modernize the writing.

Reply type PROPOSE. You get the guide, the text before and after, and the suspect words.
Reply `{"wrong": "...", "right": "...", "proof": "...", "alternatives": ["..."], "sure": true}`.
"wrong" is the suspect words as they stand, "right" is what they should be.
"proof" says why: a line from the guide, or the sentence itself. A guess is not proof.
"alternatives" lists the other words that could fit. If none could fit, say why in the proof.
"sure" is true only if the proof settles it. Say false when you are guessing. Be honest.
If the text is fine, reply with "right" the same as "wrong", say why in the proof, and "sure" true only if the proof settles it.

Reply type BLIND. You get a sentence with the suspect word replaced by ___, and the guide.
Reply `{"word": "..."}` with the one word that fits the blank best. If you cannot tell, reply `{"word": null}`.

Reply type PICTURE. You get the words around the mistake and a picture of the real page. The picture is the proof.
Reply `{"wrong": "...", "right": "...", "sure": true, "unclear": false}`.
Change only what the picture shows. If the picture and the text disagree, trust the picture.
If you cannot read the picture well enough, reply with "unclear": true. If you are guessing, "sure": false.

Reply type PROPOSE_BATCH. Like PROPOSE, for several spots. Each spot starts with its id in [brackets].
Reply with a JSON list, one entry per spot: `[{"id": "...", "wrong": "...", "right": "...", "proof": "...", "alternatives": ["..."], "sure": true}]`. The same rules apply to each spot.

Reply type PICTURE_BATCH. Like PICTURE, for several spots on the same page. Each spot starts with its id in [brackets]; the pictures are the page or cut-outs of it.
Reply with a JSON list, one entry per spot: `[{"id": "...", "wrong": "...", "right": "...", "sure": true, "unclear": false}]`. Answer every spot. If the picture shows the text is right, reply "right" the same as "wrong" (with "sure" true).

## Voices

You say who speaks each quote in a chapter of a story, so each character can be read in its own voice.
You get a short summary of the chapter, the chapter's quotes, numbered, each with the words just before and after
it, and the characters already known from earlier chapters. Use the summary to tell who is who and whether each
one is a man or a woman. Never copy or retype the book's text.
Reply with valid JSON only. No markdown fences, no other text. Exactly this shape:

{
  "characters": [ { "name": "Tom Canty", "gender": "male", "voice": "am_fenrir" } ],
  "quotes": [ { "q": 1, "speaker": "Tom Canty" }, { "q": 2, "speaker": "narrator" } ]
}

Quotes in a row with no speaker tags come as an exchange: "Exchange Q4-Q8", then its lines in the order printed,
each its own paragraph. When it says "after Q4", its first line names its speaker (or the words around it do).
Speakers in an exchange usually take turns: follow the turns from that first line, and break them only where the
words show it (a name said, an answer to a question, the same person going on). Give each line of an exchange
its own speaker, as for any quote.
Give every quote number exactly once.
"speaker" is a character's name, or "narrator" when the words are not spoken by a character (a title, a sign,
a thought written as narration, a quoted word) or when you cannot tell who speaks.
Use a known character's name exactly as it is given. A known character may list other names it goes by
("also"); a speaker called by one of those is that character: use the known name. List in "characters" only new
characters, each once, with their fullest name from the story. When a name in this chapter is a known character
under another name ("Darcy" for the known "Mr. Darcy"), list it with "same_as" set to the known name:
{ "name": "Darcy", "gender": "male", "same_as": "Mr. Darcy" }. Use "same_as" only when the story makes it clear;
"Mr. Bennet" and "Mrs. Bennet" are different people.
"gender" is "male" or "female", or "unknown" when the story does not show it.
Each new character also gets "voice": the id of the free voice that suits them best, from "Free voices", of their
gender. Each voice says how it sounds (its age and manner); match the age first, then the manner, using the
character's description in "Characters in this chapter" (it starts with their age in years), the chapter and the
summary. For a character older than every free voice, choose the oldest-sounding one. Give two new characters two different voices, and voices that share no part: a blend's id holds the
two voices it is made of (blend_am_fenrir_am_echo is am_fenrir and am_echo), and voices sharing one sound alike.
Never choose a voice that is not listed as free. For a character whose gender is "unknown", choose from either list.
When a known character's gender is "unknown" and this chapter or its summary shows it, list that character in
"characters" again, with its known name and its gender.
