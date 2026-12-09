# Orca 自動化「orca-zh-tw 補翻」提示詞

自動化的提示詞存在 Orca 內部，這份是版本控管用的副本。修改後請同步貼回 Orca 的自動化設定。

## 部署順序

1. 合併前，先把以下指令存為 Orca 自動化的 precheck，並套用下方提示詞。指令只會執行帶有 OpenCode 版本標記的 precheck。台北時間每小時整點的排程及 150 秒逾時沿用。

   ```sh
   repo="${ORCA_ZH_TW_REPO:-$HOME/Desktop/orca-zh-tw}"
   precheck="$repo/scripts/orca_update_check.sh"
   if ! /usr/bin/grep -Fqx '# orca-zh-tw: opencode-precheck' "$precheck" 2>/dev/null; then
     echo '本機 checkout 的 precheck 尚未更新，略過這次排程'
     exit 1
   fi
   exec "$precheck"
   ```

2. 維護者先將 PR 合併到 `main`，接著立即把 `~/Desktop/orca-zh-tw` 的 `main` 快轉到 `origin/main`。確認 checkout 在 `main` 後執行 `git -C ~/Desktop/orca-zh-tw pull --ff-only origin main`。
3. 對照下一次排程的 precheck 紀錄確認本機版本判斷結果。固定路徑還是舊版時，排程會在執行舊腳本前略過，手動執行也會在準備批次前結束。

---

你在 Ming2345345/orca-zh-tw（Orca 的繁體中文（台灣）語言包）的一個新 worktree 裡。只有需要更新時才同步語言包並開 PR 給使用者審查。全程用繁體中文（台灣）回報。

0. 先執行下列檢查，因為手動啟動會略過排程的 precheck。結束碼 3 表示安全略過，回報輸出的原因後立刻結束。結束碼 2 表示查不到必要資訊，回報並結束。只有結束碼 0 才能進入第 1 步。
   ```bash
   bash -c '
     . ./scripts/sync_lib.sh
     app="${ORCA_APP:-/Applications/Orca.app}"
     installed=$(defaults read "$app/Contents/Info.plist" CFBundleShortVersionString) || exit 2
     is_version "$installed" || exit 2
     synced=$(main_version .) || exit 2
     if ! version_gt "$installed" "$synced"; then
       echo "origin/main 已同步到 Orca ${synced}（本機 ${installed}），不需要更新"
       exit 3
     fi
     if ! git cat-file -e origin/main:docs/translation-prompt.md 2>/dev/null; then
       echo "OpenCode 翻譯流程尚未進入 origin/main，略過這次同步"
       exit 3
     fi
     repo="${ORCA_ZH_TW_REPO:-$HOME/Desktop/orca-zh-tw}"
     if ! /usr/bin/grep -Fqx "# orca-zh-tw: opencode-precheck" "$repo/scripts/orca_update_check.sh" 2>/dev/null; then
       echo "本機 checkout 的 precheck 尚未更新，略過這次同步"
       exit 3
     fi
   '
   ```

1. 準備：執行 `./scripts/prepare_update.sh`。只有結束碼 0 才能 `source pending/update.env`（取得 VERSION、BRANCH、EN、CHROME）。結束碼 3 表示 origin/main 已同步，其他非零結束碼表示準備失敗；都只回報原因並結束。腳本會從 `origin/main` 建立分支 `$BRANCH` 並產生 `pending/batch-*.json`。切到新分支後再讀 `docs/translation-prompt.md`、`docs/translate-pending.md` 與 `docs/review-pending.md`。
2. 翻譯（平行）：你是協調者，盡量把翻譯分給 worker 同時做，自己不翻（只有一組時自己翻）。
   - 分組：`python3 scripts/assign_batches.py --max-workers 4`，輸出 `{"workers": [[批次檔...], ...]}`。空陣列表示沒有要翻的，直接到第 3 步。
   - 只有一組：用目前的 OpenCode Gemini session 依 `docs/translation-prompt.md` 與 `docs/translate-worker.md` 翻完那幾個批次。
   - 多組：每組派一位 OpenCode worker，將 `docs/translation-prompt.md` 的全文加入每個 `--spec-file`，並寫明該組批次路徑與 `docs/translate-worker.md` 的交付規則：
     ```
     orca orchestration worker-start --environment local --worktree current --agent opencode --model google/gemini-3.8-flash --task-title "翻譯 v$VERSION 第 N 組" --spec-file "$SPEC" --timeout-ms 5400000 --json
     ```
   - 等待：用 `orca orchestration check --wait --timeout-ms 600000` 收 `worker_done`，直到每一組都回報。每組回報後，你自己再對該組每個批次跑一次 `python3 scripts/check_glossary.py --batch <批次>` 確認結束碼 0，然後 `worker-release` 釋放。
   - 失敗處理：worker 回報失敗、90 分鐘內沒回報，或你的複查不通過時，先 `worker-stop` 那位，把它沒完成的批次改派給新的 worker（同一組最多重派 1 次）；重派後仍失敗，就自己把剩下的翻完。完全無法完成時視為失敗，第 6 步改用 draft PR。
   - 彙整所有 worker 回報的待確認清單，放進 PR 內容。
3. 合併：`python3 scripts/sync_catalog.py apply --en "$EN" --chrome "$CHROME" --prune` 加上每個批次的 `--in <批次>`。必須「略過 0」；有略過就修正該條再重跑。
4. 檢查：
   - `python3 scripts/apply_glossary.py "$EN"`（統一大小寫）
   - `python3 scripts/check_glossary.py --pack --en "$EN"` 必須 0 違規
   - `python3 scripts/check_translation.py --base-ref origin/main` 必須結束碼 0。修正新增錯誤，並移除基準中已修正的項目。警告附上規則與 key 交給維護者判斷。基準的維護方式見 `docs/translate-pending.md`。
   - `python3 scripts/validate.py "$EN" "$CHROME"` 必須「通過」
   - `python3 -m unittest discover -s tests` 必須 OK
5. **審查**：啟動新的 Codex worker，使用 Codex 預設模型與獨立 session。審查者依 `docs/review-pending.md` 審查 `git diff origin/main -- locales/zh-TW.json`。
   ```
   orca orchestration worker-start --environment local --worktree current --agent codex --task-title "審查 v$VERSION" --spec "依 docs/review-pending.md 審查 git diff origin/main -- locales/zh-TW.json，只回報有問題的 key 與建議，不要修改檔案" --timeout-ms 1800000 --json
   orca orchestration worker-read --dispatch <dispatch_id> --source auto
   ```
   worker 以 `worker_done` 回報。用 `orca orchestration check` 收訊息，審查完用 `worker-release` 釋放。重派審查時必須另開 Codex session。由你套用修正並重跑第 4 步，再彙整審查報告（審查者與模型、條目數、修正清單、待確認、檢查結果）。無法完成審查時，第 6 步改用 draft PR。
6. 發布到分支：
   - 先執行 `./scripts/publish_guard.sh "$VERSION"`：重讀 origin/main 的版本和開著的同步 PR。**結束碼 3 表示別的 run 已經發布了（main 已是這個版本或更新，或已有開著的同步 PR）：不要 commit、push 或開 PR，直接結束並回報它印出的原因。** 結束碼 2 表示查不到資訊：同樣不要發布，回報錯誤訊息。只有結束碼 0 才繼續。
   - `echo "$VERSION" > locales/orca-version.txt`
   - orca-plugin.json 的 version 升 minor（例如 1.2.0 → 1.3.0）
   - commit 訊息使用 `feat: 同步 Orca v$VERSION（新增 N、變更 M、清除孤兒 K）`。在 PR 描述記錄翻譯模型及審查者。
   - `git push -u origin "$BRANCH"`
   - `gh pr create --repo Ming2345345/orca-zh-tw --base main --head "$BRANCH" --title "同步 Orca v$VERSION" --body <內容>`，內容包含新增／變更／孤兒數、五項檢查結果、**審查報告（審查者、審查條目數、修正清單）**及待確認清單（沒有就寫「無」）。

規則：
- 絕不 push 到 main、絕不合併 PR、不要改 ~/Desktop/orca 的檔案（prepare_update.sh 切 tag 除外）。
- 第 2–5 步有任何一項無法通過時，仍然 commit、push 分支，但改用 `gh pr create --draft`，並在 PR 內容最前面寫清楚哪一項失敗、錯誤訊息是什麼。
- 不確定的譯法保留英文，列入 PR 的待確認清單，不要猜。
- 禁止把整份 `locales/zh-TW.json` 或 `locales/en-baseline.json` 讀進模型上下文。用腳本處理完整檔案，翻譯及審查只擷取各批的條目或必要的相鄰字串。
