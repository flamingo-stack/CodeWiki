# Frontend Template Utils

The Frontend Template Utils module provides the small rendering layer used by CodeWiki's web interface. It wraps Jinja2 around in-memory template strings and exposes specialized helpers for the two recurring frontend fragments: module navigation and documentation-generation job lists.

The module is intentionally stateless at the helper level. Callers supply a template or data structure, and the module returns an HTML string that can be inserted into a response or a larger page template.

## Purpose and Scope

The Frontend Template Utils module has three responsibilities:

- Render arbitrary Jinja2 templates supplied as strings.
- Convert a module-tree dictionary into navigation markup, including the active-page state.
- Convert a collection of job objects into status-oriented job cards and a documentation link for completed jobs.

It does not own HTTP routes, job storage, repository processing, cache persistence, or Markdown conversion. Those concerns remain with the frontend route, background-worker, cache, and documentation-viewer components. The route layer calls `render_template` to render complete pages and can use the specialized helpers when composing page fragments.

## Architecture Overview

```mermaid
flowchart TD
    Routes["Frontend Routes"] --> Render["render_template"]
    Routes --> Navigation["render_navigation"]
    Routes --> Jobs["render_job_list"]
    Navigation --> Render
    Jobs --> Render
    Render --> Loader["StringTemplateLoader"]
    Loader --> Jinja["Jinja2 Environment"]
    Jinja --> Html["Rendered HTML"]
    Background["Background Worker"] --> JobData["Job Objects"]
    JobData --> Jobs
    ModuleTree["Module Tree Data"] --> Navigation
```

`StringTemplateLoader` is the adapter between a raw Python string and Jinja2's loader API. `render_template` creates the environment for each call, obtains a template using the empty template name, and renders it with keyword arguments from the supplied context.

## Components

### String Template Loader

`StringTemplateLoader` subclasses Jinja2's `BaseLoader` and stores one template string during construction. Its `get_source` implementation returns:

- The stored string as the template source.
- No filesystem filename, because the template is not backed by a file.
- An `uptodate` callback that always returns `True`.

This makes the loader suitable for short, application-owned templates embedded in Python constants or helper functions. It is not a file discovery mechanism and does not resolve includes or template names from a directory.

### Template Rendering

`render_template(template, context)` creates a new Jinja2 `Environment` with the following settings:

| Setting | Behavior |
| --- | --- |
| Loader | Uses `StringTemplateLoader` with the supplied string |
| Autoescape | Enables autoescaping for HTML and XML templates through `select_autoescape` |
| `trim_blocks` | Removes the first newline after a Jinja2 block |
| `lstrip_blocks` | Removes indentation before Jinja2 block tags |

The helper then retrieves the template with the empty name and calls `render(**context)`. Consequently, context keys become Jinja2 variables, and callers should pass a dictionary whose keys match the expressions used by the template.

The helper returns the final rendered string. Jinja2 exceptions are not caught here, so malformed syntax, missing required operations, or invalid object access propagate to the caller for handling at the route or request boundary.

### Navigation Rendering

`render_navigation(module_tree, current_page="")` builds navigation from a dictionary whose entries represent top-level sections. Each section may contain:

- `components`: a truthy value indicating that an overview link should be shown.
- `children`: a dictionary of child module keys to child data.

The generated fragment contains a section heading, an optional overview link, and one link per child. Module keys are transformed for display by replacing underscores with spaces and applying title casing. Links use the raw keys in their paths:

- A section overview becomes `/<section_key>.md`.
- A child page becomes `/<child_key>.md`.

The `current_page` argument is compared with those filenames. A matching link receives the `active` CSS class; no separate active state is added to the section heading. An empty or falsey module tree returns an empty string without invoking Jinja2.

Because child links are emitted as root-relative Markdown paths, the caller is responsible for providing keys that are unique in the generated documentation URL space and for mounting the fragment in a page where those paths are valid.

### Job List Rendering

`render_job_list(jobs)` renders one job card for each item in the supplied list. Each job is expected to expose attributes compatible with the template:

- `repo_url` for the repository identifier shown in the header.
- `status` for the CSS status class and display label.
- `progress` for optional progress text.
- `docs_path` and `job_id` for the completed-job action.

The helper returns an empty string for an empty or falsey list. For non-empty input, each item contains the repository URL and title-cased status. Progress is shown only when the value is truthy. A `View Documentation` action is shown only when the status is exactly `completed` and `docs_path` is truthy; the action points to `/docs/<job_id>`.

The template uses attribute access rather than dictionary indexing. Dataclasses and other objects exposing the documented attributes can therefore be passed directly, while plain dictionaries should only be used if Jinja2 can resolve their keys through its attribute lookup behavior.

## Data Flow

```mermaid
flowchart LR
    Input["Caller Input"] --> Choice{{"Rendering Helper?"}}
    Choice -->|"Generic template"| Generic["render_template"]
    Choice -->|"Module tree"| Nav["render_navigation"]
    Choice -->|"Job list"| List["render_job_list"]
    Nav --> NavTemplate["Navigation Template String"]
    List --> ListTemplate["Job List Template String"]
    Generic --> Environment["Jinja2 Environment"]
    NavTemplate --> Generic
    ListTemplate --> Generic
    Environment --> Output["HTML String"]
```

The specialized helpers are thin wrappers. They prepare a fixed template and context, then delegate all interpolation and escaping behavior to `render_template`.

## Navigation Process Flow

```mermaid
flowchart TD
    Start["Receive Module Tree"] --> Empty{{"Tree Is Empty?"}}
    Empty -->|"Yes"| EmptyOutput["Return Empty String"]
    Empty -->|"No"| Sections["Iterate Sections"]
    Sections --> Heading["Format Section Heading"]
    Heading --> Overview{{"Has Components?"}}
    Overview -->|"Yes"| OverviewLink["Add Overview Link"]
    Overview -->|"No"| Children{{"Has Children?"}}
    OverviewLink --> Children
    Children -->|"Yes"| ChildLinks["Add Child Links"]
    Children -->|"No"| NextSection["Continue Sections"]
    ChildLinks --> NextSection
    NextSection --> MoreSections{{"More Sections?"}}
    MoreSections -->|"Yes"| Sections
    MoreSections -->|"No"| Result["Return Navigation HTML"]
```

The template applies whitespace controls around Jinja2 blocks. This keeps the generated navigation compact while retaining readable structure in the template source.

## Job List Process Flow

```mermaid
flowchart TD
    JobStart["Receive Jobs"] --> JobEmpty{{"Jobs Is Empty?"}}
    JobEmpty -->|"Yes"| JobEmptyOutput["Return Empty String"]
    JobEmpty -->|"No"| Iterate["Iterate Jobs"]
    Iterate --> Header["Render Repository And Status"]
    Header --> Progress{{"Has Progress?"}}
    Progress -->|"Yes"| ProgressMarkup["Render Progress"]
    Progress -->|"No"| Completed{{"Completed With Docs Path?"}}
    ProgressMarkup --> Completed
    Completed -->|"Yes"| DocsLink["Render Documentation Link"]
    Completed -->|"No"| NextJob["Continue Jobs"]
    DocsLink --> NextJob
    NextJob --> MoreJobs{{"More Jobs?"}}
    MoreJobs -->|"Yes"| Iterate
    MoreJobs -->|"No"| Result["Return Job List HTML"]
```

## Integration with the Frontend

The Frontend Routes component uses `render_template` to produce HTML responses for the web interface and documentation viewer. The route layer supplies page-specific context such as repository information, messages, recent jobs, navigation data, and rendered Markdown. Frontend state is produced elsewhere:

- The background worker owns queued, processing, completed, and failed job state.
- The cache manager supplies cached documentation paths and cache-backed results.
- The frontend models describe submission and job-status data.
- The web configuration supplies output and cache directory settings, but it is not read directly by this module.

A typical request path is therefore:

```mermaid
sequenceDiagram
    participant Browser
    participant Routes as Frontend Routes
    participant Utils as Frontend Template Utils
    participant Jinja as Jinja2
    participant BrowserPage as HTML Response
    Browser->>Routes: Request page or documentation
    Routes->>Routes: Collect job, navigation, and page data
    Routes->>Utils: render_template(template, context)
    Utils->>Jinja: Create environment and load string template
    Jinja-->>Utils: Rendered HTML
    Utils-->>Routes: HTML string
    Routes-->>BrowserPage: Return HTML response
```

The specialized functions can be used before or inside a larger page render. They do not communicate with the worker or cache and do not perform I/O.

## Template and Escaping Behavior

HTML and XML autoescaping is enabled through Jinja2's `select_autoescape(['html', 'xml'])`. Values inserted into the supplied templates are therefore escaped according to Jinja2's environment rules when the template is treated as an HTML or XML template. The inline navigation and job-list templates are rendered through the empty template name, so callers should still treat all input as untrusted and avoid marking arbitrary values as safe.

The module does not sanitize URLs, validate job identifiers, or enforce authorization. Those controls belong at the route and data-validation boundaries. In particular, a caller should ensure that:

- Repository and documentation URLs are valid for the target page.
- `job_id` values are safe for use in a URL path.
- The supplied template is trusted application code.
- Context objects do not expose unintended properties through template expressions.

## Error and Edge-Case Behavior

- A falsey module tree produces `""` from `render_navigation`.
- A falsey job collection produces `""` from `render_job_list`.
- A missing expected object attribute may cause a Jinja2 rendering error or an empty/undefined value depending on the expression and Jinja2 behavior.
- Invalid Jinja2 syntax or rendering failures propagate from `render_template`.
- A job with a status other than the exact string `completed` does not receive a documentation action.
- A completed job without `docs_path` does not receive a documentation action.
- A navigation section without `components` and without `children` still produces its section wrapper and heading.

## Extension Guidance

When adding a new helper, keep the existing separation of responsibilities:

1. Define a small, trusted template string close to the helper.
2. Document the input shape explicitly.
3. Build a context dictionary with stable names.
4. Delegate rendering to `render_template` so escaping and whitespace behavior stay consistent.
5. Keep persistence, authorization, URL validation, and business rules outside the template utility layer.

If templates become large, require inheritance, or need filesystem-based includes, a dedicated Jinja2 environment and a file-backed loader would be more appropriate than expanding `StringTemplateLoader`. Such a change would also require explicit handling for template paths, caching, and loader security.

## Operational Characteristics

The helpers are synchronous and perform only in-memory work. `render_template` creates a fresh environment for every call, which keeps calls isolated but means environment construction is repeated. This is appropriate for the small inline templates currently used by the frontend. If rendering volume or template size grows substantially, a shared, carefully configured environment could reduce overhead, but it would introduce shared state and require a review of template caching and thread-safety assumptions.

## Source Location

The implementation is located in `codewiki/src/fe/template_utils.py` and contains `StringTemplateLoader`, `render_template`, `render_navigation`, and `render_job_list`.
