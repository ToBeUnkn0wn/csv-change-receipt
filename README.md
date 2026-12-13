# CSV change receipt

Two files can have the same number of rows and still disagree. This command compares two exports by a stable key. It points you to the physical lines and columns that changed without copying customer values into a ticket or chat.

**Python 3.10+ · Standard library · Local files only · No installation**

## Try it on four invoice lines

Download [the source ZIP](https://github.com/ToBeUnkn0wn/csv-change-receipt/archive/refs/heads/main.zip), extract it and open a terminal in the extracted folder. Use `python3` instead of `python` if needed.

```sh
python csv_receipt.py examples/before.csv examples/after.csv --key invoice --key line
```

```text
CSV change receipt
------------------
Rows      4 before, 4 after
Keys      1 removed, 1 added
Matched   2 changed, 1 unchanged
Cells     2 changed, 1 cleared
Columns   0 removed, 0 added
Before column 3 -> after column 3   1 changed, 0 cleared
Before column 5 -> after column 5   1 changed, 1 cleared

Example locations (physical lines, starting at 1)
Before lines 4   removed
After lines 5   added
Before line 2 -> after line 2   changed before columns 3
Before line 3 -> after line 3   changed before columns 5
```

[Compare the original](examples/before.csv) with [the re-export](examples/after.csv). Invoice A105 disappeared and A107 appeared. In the two lines of A104, a spreadsheet stripped two zeros from a product code and a warehouse value went missing. Counting rows would have missed all four problems.

## Use it on your exports

Choose a column that identifies a row in **both** files. Repeat `--key` for each part of a composite key. Use the invoice and line number together when one invoice spans several rows.

```sh
python csv_receipt.py old.csv new.csv --key order_id --show-headers
python csv_receipt.py old.tsv new.tsv --key sku --delimiter tab --json --examples 0
python csv_receipt.py before.csv after.csv --key record_id --fail-on-change
```

| Option | What it changes |
| --- | --- |
| `--key NAME` | Match by this header, repeated for composite keys. Required. |
| `--delimiter` | Select `comma` (default), `semicolon`, `pipe` or `tab` for both files. |
| `--examples N` | Include up to N locations per kind of change, from 0 to 50. Default 3. |
| `--show-headers` | Include the names of changed, added and removed columns. |
| `--json` | Write a machine-readable receipt to standard output. |
| `--evidence` | Include both SHA-256 file hashes, key column positions in order and comparison settings. |
| `--fail-on-change` | Exit 1 if values, keys, column layout or the relative order of matched rows changed. |

A completed comparison normally exits 0. Invalid input exits 2. The program opens both files for reading and writes its report to the terminal. If you redirect output, choose a new file.

## What the counts mean

- **Changed** counts a matched row once if any shared field changed. Added and removed columns are reported separately. Column swaps do not change cell counts.
- **Cleared** counts nonempty fields that became empty on matched rows. These cells are already in the changed total. Spaces are data.
- **Locations** start at physical line 1 for the header. A record with quoted line breaks is identified by its first line. Column numbers start at 1.
- **Order** compares the keys common to both files. Inserting a new record does not by itself count as reordering.
- **Keys** are compared as exact strings. A changed key becomes one removal and one addition. The command stops on a missing, repeated or whitespace-only key.

## Repeat a check on the same files

Use the optional evidence block when a teammate needs to confirm which exports you compared.

```sh
python csv_receipt.py examples/before.csv examples/after.csv --key invoice --key line --evidence --json
```

Keep the two inputs. For each file, compare the recorded digest with the SHA-256 of the original bytes. The reader hashes the bytes in the same pass it parses. A new export with different quoting, a byte order mark or different line endings can have a different digest even when all the parsed values match. A hash difference alone leaves `--fail-on-change` at zero.

The ordered key pairs give the 1-based column numbers on each side. The first pair corresponds to the first `--key`. The `exact-text-v1` rule treats `01`, `1`, `1 ` and `null` as four distinct strings. Blank components and duplicate keys stop the comparison. The receipt records the tool version, delimiter, sample limit and header option. No timestamps or paths are included.

**Keep evidence private when needed.** Someone who has a possible copy of an export can use the hash to confirm it. Leave `--evidence` off for a public example unless both files are public.

## Scope and privacy

Use UTF-8 text with a header and one delimiter. A UTF-8 byte order mark is fine. The reader understands quoted commas, double quotes and embedded line breaks. It skips and counts empty physical records. It rejects duplicate headers and uneven rows. Values stay literal, including leading zeros, spelling and date formats. Quoting style and line endings between records are ignored.

Both exports must fit in memory. Python’s CSV field size limit applies. The change counts cover parsed data and layout. Use the optional hashes to check file identity separately.

The command makes no network calls. The default report contains counts and locations. It omits file paths, column names and cell contents. Counts and positions can still reveal information about your data. Check the receipt before sharing and keep the source files private.

## Test and contribute

```sh
python -m unittest -v
```

The tests include a deterministic set of 120 shuffled comparisons. If you find an issue, please open it with invented rows and the expected result. Never paste real client exports. This project was developed with AI and tested against the included examples.

## An experiment with six invoices

Why stop on a repeated key? Imagine that invoices A through F are worth $10, $12, $14, $16, $18 and $20. Joining them to a lookup can give you A, A, C, D, F, F. You still have six rows worth $90. Two invoices disappeared and two are counted twice.

Run [the experiment](examples/join_checks.py) with Python and SQLite to see how many lookup tables can hide that kind of error.

```sh
python examples/join_checks.py
```

Each of six lookup rows can reference any invoice. Of 46,656 ordered inputs, 4,332 preserve both the row count and the sum. Only 720 match every invoice exactly once. These figures describe this invented set of inputs. They do not estimate failure rates in real exports.

## Support

If the check saved you time, [support the project on Ko-fi](https://ko-fi.com/0x0xhidden). The tool is free under the [MIT licence](LICENSE).

Need help deciding which records to keep? [CSV Repair Desk](https://csv-repair-desk-bvn.pages.dev/#sample) has a worked example, a free browser preview and fixed-price cleanup options.
