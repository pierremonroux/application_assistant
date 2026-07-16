# application_assistant

`application_assistant` is a local Flask application for building job application documents from reusable profile data.

It helps you:

- generate a tailored resume PDF from a LaTeX template;
- select the most relevant projects for a specific role;
- generate cover letters with OpenAI or Anthropic models;
- answer application form questions using a resume, job description, and company research;
- keep generated documents local by default.

The public repository ships with a fictional sample profile only. Replace the sample data with your own profile locally before using it for real applications.

## Why This Exists

Job applications often require small, repeated edits:

- changing the projects shown on a resume;
- tailoring coursework and skills to a role;
- reusing a resume PDF when writing a cover letter;
- researching a company before drafting application text;
- answering similar application questions without starting from scratch.

This app centralizes those repeated tasks in one local web interface.

It is intentionally not a hosted service. Your resumes, API keys, and generated history stay on your machine unless you decide to publish or sync them.

## Main Features

### Resume Builder

The Resume tab lets you generate a PDF resume from `default_resume.tex`.

You can customize:

- paper format, `US Letter` or `A4`;
- output PDF filename;
- email address;
- concentration;
- graduate coursework;
- undergraduate coursework;
- programming skills;
- libraries;
- selected projects.

The app inserts those values into the LaTeX template, compiles it with `pdflatex`, downloads the PDF, and stores a local history entry.

### Project Recommendation

The Resume tab also includes a project recommendation workflow.

You paste a job description, choose an AI model in the Profile tab, and ask the app to recommend the most relevant projects from `projects.json`.

The recommendation step can also cache company research for reuse in the Cover Letter and App Q&A tabs.

### Cover Letter Generator

The Cover Letter tab can:

- use an uploaded resume PDF or a resume from local history;
- research a company using model tool calls;
- select relevant resume items;
- generate a LaTeX cover letter;
- recompile edited LaTeX into a PDF.

Prompts and templates are editable through the Profile tab.

### Application Q&A

The App Q&A tab helps answer application form questions.

Inputs:

- resume PDF;
- job description;
- application questions;
- optional candidate note;
- selected AI models.

Output:

- tailored answers grouped by question;
- research context;
- selected background items used by the model.

### Profile Management

The Profile tab contains editable settings and data:

- API keys stored in browser `localStorage`;
- model list;
- prompt list;
- experience descriptions used for document generation;
- project catalog;
- base LaTeX resume template.

## Project Structure

```text
application_assistant/
  app.py                  Flask backend and document generation logic
  templates/index.html    Single-page web UI
  default_resume.tex      Base resume LaTeX template
  projects.json           Project catalog used for resume selection
  cl_prompts.json         Cover letter prompt templates
  cl_templates.json       Cover letter LaTeX templates
  cl_models.json          Configured AI model list
  courses.json            Example coursework presets
  requirements.txt        Python dependencies
  .gitignore              Keeps generated/private data out of Git
  .env.example            Placeholder for local environment variables
```

Generated local files are intentionally ignored:

```text
resume_history/
resume_history.json
experiences_desc.json
.env
```

## Data Files Explained

### `default_resume.tex`

This is the base resume template.

The app currently expects the template to contain:

- one email link in the header;
- one graduate education line with a `Concentration in ...` segment;
- two `Coursework:` bullet lines;
- a `%-----------PROJECTS-----------` section;
- `Programming Skills` and `Libraries` lines in the skills section.

If you heavily change the template structure, update `build_latex()` in `app.py` so the replacement rules still find the correct LaTeX blocks.

### `projects.json`

This file stores the project catalog.

Each project has:

```json
{
  "id": "job_tracker",
  "name": "Job Application Tracker",
  "sort_date": "2026-05",
  "date_display": "May 2026",
  "skills": ["Python", "Flask", "SQLite"],
  "items": [
    "Built a local web app to track applications, interviews, contacts, and follow-up reminders."
  ],
  "description": "Longer text used by AI recommendation and writing workflows."
}
```

Field notes:

- `id` must be stable and unique.
- `sort_date` controls ordering. Use `YYYY-MM` for predictable sorting.
- `date_display` is what appears in the resume.
- `skills` appear next to the project name.
- `items` are LaTeX resume bullets.
- `description` gives the AI model richer context.

### `cl_models.json`

This file contains model names available in the UI.

OpenAI models are detected by prefixes such as `gpt-`, `o1`, `o3`, and `o4`.
Other model names are treated as Anthropic models.

### `cl_prompts.json`

This file stores reusable prompts.

Prompts can use placeholders:

```text
{{COMPANY_RESEARCH}}
{{SELECTED_DESCRIPTIONS}}
{{JOB_DESCRIPTION}}
{{RESUME}}
```

The app replaces these placeholders before calling the selected model.

### `cl_templates.json`

This file stores LaTeX cover letter templates.

Templates are optional because many prompts already include a complete LaTeX structure, but they are useful if you want multiple letter layouts.

### `experiences_desc.json`

This file is created locally when you edit experience descriptions in the UI.

It is ignored by Git because it often contains personal work history.

## Privacy Model

This app is designed for local use.

Sensitive data can appear in:

- generated PDFs;
- `resume_history/`;
- `resume_history.json`;
- edited experience descriptions;
- browser `localStorage`;
- API keys typed into the Profile tab;
- customized prompts and templates.

The public repository ignores generated histories and local overrides.

Before publishing a fork, scan for personal data:

```bash
rg -n "your-name|your-email|your-phone|your-address|api_key|OPENAI|ANTHROPIC" .
```

Also inspect commit authors:

```bash
git log --format='%h %an <%ae>'
```

If you do not want your personal email in Git history, configure a local repository identity before committing:

```bash
git config user.name "Application Assistant"
git config user.email "application-assistant@example.com"
```

## Requirements

You need:

- Python 3.10 or newer;
- `pdflatex` installed and available in your terminal;
- optional OpenAI and/or Anthropic API keys for AI workflows.

On macOS, `pdflatex` is commonly installed through MacTeX or BasicTeX.

Check whether it is available:

```bash
pdflatex --version
```

## Installation

Clone the repository:

```bash
git clone https://github.com/pierremonroux/application_assistant.git
cd application_assistant
```

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Run the app:

```bash
python3 app.py
```

Open the local page:

```text
http://127.0.0.1:5001
```

## First-Time Setup

1. Open the Profile tab.
2. Add or remove model names in the model picker.
3. Edit the default resume LaTeX in the profile editor.
4. Edit projects in the project manager.
5. Edit experience descriptions if you want AI-generated letters to use richer context.
6. Go back to the Resume tab and generate a first sample PDF.

The sample profile is fictional. Replace it before using the app professionally.

## Running Without AI Keys

You can still use the resume generator without API keys.

The following features need an API key:

- project recommendations;
- cover letter generation;
- application Q&A generation.

The app asks for keys in the Profile tab and stores them in browser `localStorage`.
They are not written to the repository by default.

## Local History

When a resume is generated, the app stores:

- the PDF in `resume_history/`;
- metadata and LaTeX source in `resume_history.json`.

Only the 10 most recent entries are kept.

These files are ignored by Git because they can contain personal data.

## Common Workflows

### Generate a Resume

1. Choose paper format.
2. Choose an email.
3. Choose a concentration.
4. Edit coursework and skills.
5. Select the required number of projects.
6. Click `Generate Resume PDF`.

### Recommend Projects for a Role

1. Add an OpenAI or Anthropic key in Profile.
2. Paste a job description in the Resume tab.
3. Click `Recommend Projects`.
4. Review the selected projects and company research.
5. Generate the resume.

### Generate a Cover Letter

1. Generate a resume or upload a resume PDF.
2. Paste the job description.
3. Select a research model and writing model.
4. Choose a prompt.
5. Optionally add a candidate note.
6. Click `Generate Cover Letter`.
7. Edit the LaTeX if needed and recompile.

### Answer Application Questions

1. Upload or select a resume.
2. Paste the job description.
3. Paste the application questions.
4. Optionally add a note about tone, length, or emphasis.
5. Click `Answer Questions`.

## Troubleshooting

### `pdflatex failed`

Check that `pdflatex` is installed:

```bash
pdflatex --version
```

If it is installed, inspect the LaTeX output shown in the UI. Common issues include unescaped characters in manually edited LaTeX.

### `ModuleNotFoundError`

Install dependencies inside your virtual environment:

```bash
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

### OpenAI or Anthropic authentication errors

Confirm that:

- the API key is valid;
- the chosen model exists for your account;
- the model is listed under the correct provider.

### Project recommendations return unknown IDs

The AI model must return project IDs that exist in `projects.json`.
Try again or simplify the project descriptions.

## Development Notes

The app is intentionally simple:

- Flask serves one HTML template.
- JSON files act as lightweight local storage.
- `pdflatex` compiles generated LaTeX.
- AI calls are optional and provider-specific.

There is no database, login system, or hosted storage.

## Publishing Your Own Version

Before pushing your own fork:

1. Replace sample data.
2. Run a privacy scan.
3. Confirm `.gitignore` excludes generated history.
4. Confirm Git commit author information is acceptable.
5. Push to your GitHub repository.

Example:

```bash
git remote add origin git@github.com:YOUR_USERNAME/application_assistant.git
git push -u origin main
```

## License

No license is included yet. Add a license before encouraging external reuse or contributions.
