## 1. Look first
- [x] 1.1 Open the "Filet mignon, talvez" trace in Langfuse and log why only one recipe came back (filters, query, loosening)

## 2. Tests first
- [ ] 2.1 One test per new scenario
- [ ] 2.2 Add the conversation from the proposal as a new eval case (`meat-pt`)
- [ ] 2.3 Run them and see them fail

## 3. Implementation
- [ ] 3.1 Running food request in the state, updated by the understand step, used by every search
- [ ] 3.2 `details` intent and the recipe card without image
- [ ] 3.3 Short answers keep the context
- [ ] 3.4 Replies fit the number of options
- [ ] 3.5 Junk title rule in the search agent
- [ ] 3.6 Web chat layout
- [ ] 3.7 Full-text index on title and merged search in the store
- [ ] 3.8 Prompt rules: no cuisine from a dish name, loosened filters stop mattering

## 4. Check
- [ ] 4.1 All tests pass
- [ ] 4.2 Re-run the conversation from the proposal and the brief's Spanish one in the web chat, and take a screenshot of each
- [ ] 4.3 Run the eval suite on the local store and log the results in the README
