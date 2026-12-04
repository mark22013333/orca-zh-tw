# Orca 繁體中文（台灣）翻譯提示詞

依每條的 key 與英文原文，翻成自然、簡潔的台灣介面用語。`changed` 條目從既有譯文出發，依新英文修正語意。遇到歧義時查相鄰條目或該 key 的介面用途。以下是 `docs/zh-TW-glossary.md` 的常用規則。

- 一般介面用語用中文：Settings＝設定、workspace＝工作區、terminal＝終端機、host＝主機、project＝專案、file＝檔案、folder＝資料夾、path＝路徑、command＝指令、link＝連結、tab＝分頁、pane＝窗格、browser＝瀏覽器、remote＝遠端、local＝本機、server＝伺服器、account＝帳號、review＝審查、provider＝供應商、automation＝自動化。
- keyboard shortcut、shortcut key、keybinding 等明指按鍵組合時用「快速鍵」；單獨的 shortcut 用「捷徑」。若原文只寫 shortcut，但介面情境指向按鍵組合，列入「待確認」，由維護者逐條決定。禁用「快捷鍵」。
- 台灣用語：default＝預設、refresh＝重新整理、access＝存取、sign in＝登入、message＝訊息、history＝記錄、share＝分享；共用資源用「共用」。remove＝移除，delete＝刪除。
- 保留英文：agent、worktree、session、branch、commit、repo（repository）、PR（pull request）、MR（merge request）、diff、hook、token、LLM 的 prompt、plugin、artifact、worker、daemon、upstream、Git 的 clone／checkout／rebase／stage／stash／fork、CLI／API／SSH／VM／WSL。產品名稱與 Issue、Cookie 維持指定拼法。中文句中英文術語通常小寫。subagent＝子 agent，proxy＝代理。
- 依情境選詞：runtime＝執行環境；LLM context＝上下文、擷取內容＝內容、context menu＝右鍵選單；skill＝技能，只有介紹文字第一次出現可用「技能（skill）」；額度 usage＝用量，資源 usage＝使用量；外部服務用「串接」、網路用「連線」、硬體用「連接」；Orca Relay 是產品名稱，SSH relay 譯「中繼」。介面路徑沿用實際標籤，例如 Chat UI＝聊天介面。
- 只翻譯字串值。保留 key、所有 `{{…}}`／`{name}`、HTML 標籤（含屬性及開關順序）、反引號程式碼、指令與快速鍵符號（⌘、⇧ 等）。標籤之間的介面文字照常翻譯。中文與英文、數字之間加半形空格，中文內文用全形標點。按鈕、選單及標題盡量簡短。無法確認的術語保留英文，並依交付格式回報。
