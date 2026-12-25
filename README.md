# markuplint-pre-commit

A [pre-commit](https://pre-commit.com/) hook for [markuplint](https://markuplint.dev/), an HTML linter.

This is an unofficial mirror: each tag installs the markuplint version of the same number from
[npm](https://www.npmjs.com/package/markuplint).

## Usage

Requires Node.js 24 or later.

Add this to your `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/Bubu-Droid/markuplint-pre-commit
    rev: v5.11.0
    hooks:
      - id: markuplint
```

Or, with [prek](https://github.com/j178/prek), add this to your `prek.toml`:

```toml
[[repos]]
repo = "https://github.com/Bubu-Droid/markuplint-pre-commit"
rev = "v5.11.0"
hooks = [{ id = "markuplint" }]
```

The hook uses your project's [markuplint configuration](https://markuplint.dev/docs/configuration), or markuplint's
recommended preset if there is none.

### Fixing files

To fix violations automatically where markuplint supports it, pass `--fix`:

```yaml
hooks:
  - id: markuplint
    args: [--fix]
```

When the hook changes a file, the commit is stopped so that you can review and stage the changes.

### Vue, JSX and other syntaxes

By default the hook only checks HTML files. For other syntaxes, set `types` and add the
[plugins](https://markuplint.dev/docs/guides/beyond-html) you need. For example, for Vue:

```yaml
hooks:
  - id: markuplint
    types: [vue]
    additional_dependencies:
      - markuplint@5.11.0
      - "@markuplint/vue-parser@5.11.0"
      - "@markuplint/vue-spec@5.11.0"
```

`markuplint` has to be listed again because `additional_dependencies` replaces the hook's own list. Remember to update
these versions when you update `rev`.

To check HTML files as well, replace `types: [vue]` with:

```yaml
types: [text]
types_or: [html, vue]
```

Then enable the plugins in your markuplint configuration:

```json
{
  "extends": ["markuplint:recommended"],
  "parser": {
    "\\.vue$": "@markuplint/vue-parser"
  },
  "specs": {
    "\\.vue$": "@markuplint/vue-spec"
  }
}
```

## Notes

- **Warnings do not fail the hook**, and pre-commit hides the output of hooks that pass. To fail on warnings, use
  `args: [--no-allow-warnings]`.
- **`--max-warnings` is not a total for the whole run.** pre-commit can split files into batches, and the limit applies
  to each batch separately.
- **Files with glob characters in their names can be skipped without an error.** markuplint reads filenames as glob
  patterns, so a file such as `[id].html` is not checked.

## License

[MIT](LICENSE)
