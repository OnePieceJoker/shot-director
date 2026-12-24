# Shot Director · 短剧导演

给一句想法、小说片段或已有剧本，`shot-director` 帮你写戏、拆分镜、定角色和场景，按镜头给出 Seedream 与 Seedance 的操作顺序和提示词。由你在外部工具生成、剪辑。Skill 不调用付费服务。

## 安装

需要 Git、Node.js 和 npx。打开终端运行，按提示选择要安装到的 Agent：

```bash
npx skills add OnePieceJoker/shot-director --skill shot-director -g
```

也可以直接指定多个 Agent，只保留自己用的名称即可：

```bash
npx skills add OnePieceJoker/shot-director --skill shot-director -g -a codex claude-code cursor -y
```

`-g` 对当前用户的所有项目生效。仅用于某个项目时，进入那个项目目录并去掉 `-g`。安装后新开会话，运行 `npx skills list -g` 可检查全局安装。更新用 `npx skills update shot-director -g`。私有仓库需要 GitHub 读取权限；若当前机器已配置 SSH，也可以把仓库名换成 `git@github.com:OnePieceJoker/shot-director.git`。

## 调用

| Agent | 输入示例 |
|---|---|
| Codex | `$shot-director 一个只给昨天送信的邮局，今天收到了自己的停业通知。帮我拍成短剧。` |
| Claude Code | `/shot-director 保留已有剧本的台词，先拆分镜，带我做第一步。` |
| Cursor | 在 Agent 聊天里输入 `/` 选择 `shot-director`，或说“使用 shot-director 为这集设计角色和场景”。 |
| 其他支持 Agent Skills 的工具 | 按宿主的技能菜单或调用语法选择 `shot-director`。 |

默认每次只做一项生成。发图可让导演判断，视频自己看，满意就说“继续”。想一次拿齐可以说“批量模式，给齐本集分镜、参考图顺序、提示词和剪辑表”。换 Agent 时先让原 Agent 给出续拍卡，在新 Agent 中调用同一技能，附上续拍卡与相关实图即可。

## 手动安装

不使用 npx 时，克隆本仓库或下载源码。把 [skills/shot-director](skills/shot-director/SKILL.md) 整个目录复制到宿主的技能目录，保留 `SKILL.md`、`references/` 和 `examples/`。不要只复制入口文件。下表路径相对于你的创作项目根目录。

| Agent | 项目级入口 |
|---|---|
| Codex | `.agents/skills/shot-director/SKILL.md` |
| Claude Code | `.claude/skills/shot-director/SKILL.md` |
| Cursor | `.cursor/skills/shot-director/SKILL.md` |

仅支持上传 Skill ZIP 的工具：压缩 `skills/shot-director/` 这一个文件夹，压缩包内应为 `shot-director/SKILL.md` 和配套目录。GitHub 的整个仓库源码包不是技能安装包。

## 看效果

[从想法写剧本和分镜](skills/shot-director/examples/story.md) · [真人对白](skills/shot-director/examples/office.md) · [纸雕悬疑批量示例](skills/shot-director/examples/paper.md)。示例是文字预演，具体生成能力以你使用的工具为准。
