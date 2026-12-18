# Module 6: Artificial Intelligence & Generative AI. Companion pack

Pathway: Digital · Level: Explorer · Source: Module 6 research pack

## 1. Illustration and diagram briefs

Shared style: flat vector, white background, Minet red as the one accent with greys, sans-serif labels, 16:9, readable on a laptop slide.

### (a) Concentric circles: AI > Machine Learning > Deep Learning > Generative AI

**Prompt:** Four nested circles, aligned toward the bottom so each ring has room for a label at its top. The innermost circle is solid red; the outer three step from light to mid grey. No text inside any icons.

| Ring (outer to inner) | Label | Plain meaning | Insurance example |
|---|---|---|---|
| 1 | Artificial Intelligence | Systems that do tasks needing human-like intelligence | A system that triages incoming requests |
| 2 | Machine Learning | Learns patterns from historical data, not only written rules | Scoring a claim for possible fraud |
| 3 | Deep Learning | Machine learning using many-layered neural networks | Reading damage from vehicle photos |
| 4 | Generative AI | Deep learning that creates new content | Drafting a reply to a policy question |

The examples in the last column are illustrative.

### (b) Flowchart: standard LLM prompting compared with RAG

**Prompt:** Two horizontal flows stacked one above the other, with matching box positions so the extra RAG steps stand out.

| Flow | Steps | Caption |
|---|---|---|
| Standard prompting | Question → Language model → Answer | "Answers from patterns learned in training. May sound right and be wrong." |
| RAG-grounded | Question → Search approved documents → Question plus relevant passages → Language model → Answer with sources → Person checks | "Answers from your own verified material. Lower risk, still needs checking." |

Highlight "Search approved documents" and "Person checks" in red. Show the document store as a locked cabinet.

### (c) Human-in-the-loop traffic light

**Prompt:** A vertical traffic light with three large lamps, each with a text panel to its right. Use red, amber and green here only, and repeat the label in words so colour is not the only cue.

| Light | Risk | Examples | Rule |
|---|---|---|---|
| Green: proceed | Low | Brainstorming, drafting internal notes with no personal data | Check before use |
| Amber: review | Medium | Customer emails, summaries of underwriting documents | A named person approves before it leaves the team |
| Red: stop and decide | High | Declining a claim, pricing a person, anything with PII in a public tool | A person makes the decision; PII never goes into public tools |

**Footnote:** "Examples are a starting point. Follow company policy."

## 2. Explainer video script (about 4 minutes)

**Title:** How does an LLM actually "think"?

[VISUAL CUE: A phone keyboard suggesting the next word.]

You type "Thank you for your" and your phone offers "message". It has not understood you. It has seen that those words often come together, and it is making a guess. Keep that picture in mind, because a large language model is built on the same basic idea, at a vastly bigger scale.

[VISUAL CUE: A sentence breaks into coloured blocks.]

First, the model breaks your text into tokens. A token might be a whole word, or just part of one. Then it asks one question: given everything so far, which token is likely to come next? It picks one, adds it to the text, and asks again. A whole paragraph is built this way, one small step at a time. It also explains why the same question can get slightly different answers: the model is often choosing among several likely options, not reading one fixed reply from a record.

[VISUAL CUE: A huge library. Pages stream into a single reader.]

How does it learn which token is likely? Imagine someone who has read through an enormous library and practised, again and again, covering the next word and guessing it. Each wrong guess adjusts them a little. After enough practice, their guesses sound fluent.

[VISUAL CUE: Lines of attention link distant words in a sentence.]

Modern models use a design called the Transformer, introduced by Vaswani and colleagues in 2017. It lets the model weigh how the words in a passage relate to each other, even when they sit far apart. In the sentence "The client cancelled the policy because it was too expensive", that is what helps it connect "it" with the policy rather than the client.

[VISUAL CUE: The reader closes the library door and answers from memory. One answer flickers red.]

Here is the catch. Our reader is answering from memory of patterns, not looking anything up. Ask about a clause in your policy wording and you may get a confident, well-written answer that is simply wrong. We call that a hallucination.

[VISUAL CUE: The reader opens a cabinet marked "approved documents" before answering.]

One remedy is retrieval-augmented generation, or RAG. Before answering, the system fetches relevant passages from your approved documents and hands them to the model with your question. It is like letting our reader open the right manual first. That lowers the risk. It does not remove it, so you still check.

[VISUAL CUE: Split screen: a chat box. Label "Demonstration".]

Now let us try it. Here is a weak prompt: "Write something about our motor policy."

[VISUAL CUE: A vague, generic paragraph appears.]

The model has to guess who it is for, what matters and how long it should be. So we get something generic, and it may invent details about cover.

[VISUAL CUE: Four labelled blocks assemble: Role, Context, Task, Format.]

Now a structured prompt. Role: "You are a customer service adviser at an insurance broker." Context: "A client asks whether windscreen damage is covered. Use only the policy extract pasted below." Task: "Draft a reply, and if the extract does not answer the question, say so." Format: "Under 120 words, plain English, with the clause you relied on."

[VISUAL CUE: A short, specific reply appears, with a clause reference highlighted.]

The reply is focused, and we can check it against the clause. The model did not become cleverer. We gave it a clearer job and better material.

Notice the instruction to say so if the extract does not answer. Without that permission, the model is more likely to fill the gap with something that merely sounds right. Then open the extract, find the clause it named, and read it yourself. That takes a minute, and it is the step that protects the client and you.

[VISUAL CUE: A client's name and ID number are blurred out before pasting.]

One more habit. Before pasting anything, remove personal information unless your company has approved that tool for it.

[VISUAL CUE: A person ticks a checklist beside the draft.]

So remember three things. The model predicts; it does not look up unless you give it something to look at. A good prompt sets the role, context, task and format. And you stay responsible for what goes out.

[VISUAL CUE: End card: "Predict. Ground. Check."]

## 3. Slides and assessment

The slide deck, presenter narration and multiple-choice questions are generated in the Course Studio, in the course "Artificial Intelligence & Generative AI".
