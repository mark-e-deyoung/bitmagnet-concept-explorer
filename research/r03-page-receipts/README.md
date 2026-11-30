# Page evidence reduction — synthetic research

The reducer separates observed unique rows, duplicates, terminal boundary, partial failure and a controlled frozen-fixture result. The frozen flag must be supplied independently by a fixture owner and cannot be inferred from offset continuity or hasNextPage=false. A live changing corpus with a terminal page is terminal_unproven, not complete. This does not supply a transactional snapshot, durable cursor, high-watermark, restart protocol or evidence of no missing records. Restart into a different snapshot must be treated as another traversal, never concatenated to this one.

Run from the root: go test -count=1 ./research/r03-page-receipts. This uses invented IDs and no upstream connection, no persistent ledger schema, no SQL, no private data, no model and no mutation. Intended for later comparison with actual disposable upstream witnesses, not to replace them.
