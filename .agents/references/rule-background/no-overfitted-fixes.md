# No Overfitted Fixes — background

The incident, rationale, and detail behind `.agents/rules/no-overfitted-fixes.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Real example this rule exists to prevent recurring

In one session, a fix for extracting a referenced element's label/number was
proposed **three separate times**, each time as a fixed text pattern:
first matching a specific ingestion metadata tag, then — once that tag
was found unreliable — matching the document's specific visible-label
format (all-caps, colon-separated) as the "safer"
replacement. Both were the same mistake at different levels of
specificity: neither would survive a different document's labeling
convention or language. The corrected fix used an LLM call to read the
real label in whatever form it takes, reusing an already-existing
upstream model call at zero new cost — the same reasoning the project
had *already* applied once for a structurally identical
problem, and then failed to apply consistently three sections later in
the same document.

A related, narrower instance of this same mistake: hardcoding a
specific structural pattern's name (e.g., "heading", "table") directly
into prompt instruction text, instead of teaching the general concept
the pattern is one example of. See
`.agents/rules/no-hardcoded-pattern-names-in-prompts.md` for that
narrower case — this rule is the general form of it, extended past
prompt wording to any fix: parsing logic, detection rules, thresholds,
regexes.
