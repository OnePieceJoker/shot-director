# Shot Director · 短剧导演

从一句创意、长篇小说或已有剧本开始，`shot-director` 负责故事开发、导演调度、分镜、试拍与返修，贯穿单片、单元剧和长篇连续剧。你用手头的工具生成和剪辑，导演负责判断下一步。技能本身不生成媒体、不上传素材、不调用付费服务。

## 按目标开始

> 把一家快打烊的早餐铺拍成三集亲情短剧，整部最多生成四次视频，先带我做第一步。

引导模式先给三集方向、首集剧本和第一张操作卡，每次只做一步。批量模式一次交付整集。也可以直接从任一阶段切入，不必初始化项目。见[《替班》三集制作示例](skills/shot-director/examples/series.md)。

| 想做什么 | 直接说 |
|---|---|
| 独立单元剧 | 同一间失物招领处，每集一个新来客，每集都要有结局。 |
| 长篇连续剧 | 先排人物关系和阶段转折，只写第一集，记住谁还不知道真相。 |
| 改编与改稿 | 把第六集改成闪回，检查哪些镜头会让第九集的真相提前泄露。 |
| 对标拆解 | 对照参考片和我们的粗剪，找出反应镜切得太早还是太晚。 |
| 审稿 | 只审这一集，不改稿。列出缺失证据、漏掉的台词和最小修法。 |
| 低成本试拍 | 先找最容易拍坏的那一镜，能剪出来的就别让我生成。 |
| 中途换工具 | 我现在只有单图首帧入口，保留已有的图，下一步怎么拍？ |
| 返修 | 第一次手坏了，第二次能用，但钥匙换到了左手。怎么接下一集？ |
| 续拍 | 接着《替班》第二集拍，先看上集的实际收尾。 |
| 剪辑交接 | 做一份全剧离线分镜预览，另导出第二集的 SRT 字幕。 |

**不绑定平台。** 没指定工具时按“生图、改图、首帧视频、静图剪辑”等能力指导。可以用豆包和即梦 AI，也可以只用一个工具或随时换工具。说出正在用什么不等于以后只用它。

## 导演怎么选拍法

同一句“门禁坏了”，观众跟女儿一起发现父亲在撒谎，还是先看穿他、等女儿发现？前一种要把摄影机放在女儿看得见的位置，让墙角一直挡住秘密；后一种要挪到侧面，第一幅就让观众看见墙后的人。镜头、首帧、走位和声音要一起变。见[《门禁》同场两种拍法与完整提示词](skills/shot-director/examples/reveal.md)。

- **只要导演方案**：“保留台词，观众不能比主角早知道。给我一个不靠切镜的拍法。”
- **要生成方案**：“我有人物照和场景图，视频只能用一张首帧。把合图词、视频词和后配声切点都给我。”
- **只修坏掉的一步**：“首图里他已经伸手了，第二声汽笛才反悔，票不能换手。只改视频词。”

已知具体模型时可参考[模型输入差异](skills/shot-director/references/models.md)，用同一场戏对照局部改图、单首帧、首尾帧、多模态参考和多镜生成。示例依据公开文档设计，不是模型实拍排名。

多镜场面会先判断哪些动作必须连续拍清，再安排生成任务。例如推盒、旁人反应、按停盒子这三个剪辑段，可以只生成一次完整推盒动作，中间借用已有反应。切回来时仍要看清手掌第一次碰到盒盖。见[整场调度与跨镜生成](skills/shot-director/references/sequence.md)。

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

发图可让导演判断，视频自己看，满意就说“继续”。必须无缝接动作时可能需要一张剪出点截图。也可以说“只写剧本”或“批量模式，给齐本集分镜、参考图顺序、提示词和剪辑表”。批量指交付文字方案，并不自动投产。

## 隔天或换工具继续拍

在能读写文件的 Agent 中说“新建作品《剧名》”，或开始持续跟拍，导演会在创作工作区的 `作品/<剧名>/` 维护文字档案。无需手建目录或填表。纯讨论不会建档，也可以说“这次不保存”。不覆盖原稿或成片。

- `项目.md`：全剧方向、知情人、伏笔、下一步和本剧美术设定。短作可像[《替班》](skills/shot-director/examples/series.md)一样一页记清画风、角色、场景、道具。
- `美术设定/`：复杂作品按需分出 `画风.md`、`角色/`、`场景/`、`道具/`，从项目页查到对应版本。默认只记素材名、用途和持有情况，不自动复制原图。
- `第01集/剧本.md`、`第01集/拍摄.md`：当集内容、镜号、操作卡、切点和实际收场。
- `制作表.md`：素材版本、依赖、计划与实拍、试错次数、剪辑时间线和可选字幕。短剧可全剧一张表；长剧可在 `第01集/` 等目录分表，根表放共用素材。全剧和各集可以分别限额。

回到同一工作区时直接说剧名和进度。换设备或无法存档时，先说“给我续拍卡”，在新会话带上卡和必要的原图、片段。卡片不能替代原始素材。

## 可选本地工具

支持 Python 3.9+ 的宿主可由 Agent 检查[制作表](skills/shot-director/references/continuity.md)和[导出分镜页、字幕](skills/shot-director/references/export.md)。只用标准库，不需要服务器、API 或额外安装包。没有 Python 仍可用文字工作流。

以下示例在仓库根目录运行。前两条只读，后两条演示导出到已有的剧目目录（请先准备目录，已有文件不会覆盖）：

```bash
python3 -B skills/shot-director/scripts/check.py skills/shot-director/examples/series.md --resume
python3 -B skills/shot-director/scripts/check.py skills/shot-director/examples/series.md --impact 握钥
python3 -B skills/shot-director/scripts/export.py skills/shot-director/examples/series.md --board 作品/替班/分镜预览.html --title 替班
python3 -B skills/shot-director/scripts/export.py skills/shot-director/examples/series.md --srt 02 作品/替班/第02集字幕.srt
```

真实项目把示例输入文件换成 `作品/剧名`，脚本会合并根表和分集表，按集号读取。单独传一个文件只检查该文件。检查范围是任务依赖、停用引用、已知生成次数和上限、镜号、时长、字幕时段；无法替人判断剧情、实际费用或成片质量。

- `--resume` 找待核对的结果或下一项可做的任务，不重复提交。
- `--impact 握钥` 找出换掉某个素材后直接和间接受影响的镜头，供导演复核，不自动重拍。
- `--board` 导出一个离线 HTML，含分集导航、镜长比例、画面、声音切点与素材索引。可选 `--stills` 嵌入指定目录中与画面任务同名的剧照。页面会包含这些图片，分享前请核对。
- `--srt` 导出指定集的字幕，可跨镜。只有计划时长时，剪辑前还要对照实录校时。

## 手动安装

不使用 npx 时，克隆本仓库或下载源码。把 [skills/shot-director](skills/shot-director/SKILL.md) 整个目录复制到宿主的技能目录，保留 `SKILL.md`、`references/`、`examples/` 和 `scripts/`。不要只复制入口文件。下表路径相对于你的创作项目根目录。

| Agent | 项目级入口 |
|---|---|
| Codex | `.agents/skills/shot-director/SKILL.md` |
| Claude Code | `.claude/skills/shot-director/SKILL.md` |
| Cursor | `.cursor/skills/shot-director/SKILL.md` |

仅支持上传 Skill ZIP 的工具：压缩 `skills/shot-director/` 这一个文件夹，压缩包内应为 `shot-director/SKILL.md` 和配套目录。GitHub 的整个仓库源码包不是技能安装包。

## 看效果

[从想法写剧本和分镜](skills/shot-director/examples/story.md) · [真人对白](skills/shot-director/examples/office.md) · [纸雕悬疑批量示例](skills/shot-director/examples/paper.md)。示例是文字预演，具体生成能力以你使用的工具为准。

## 如何判断一次改动是否有效

更新导演方法时，用同一份输入、相同工具限制和同一预算比较改动前后。记录初稿、实际采用的镜头和返修原因，不只展示最好的一次。分三类看结果：

| 观察对象 | 记录什么 | 不能据此推断什么 |
|---|---|---|
| 制作表与交付文件 | 漏镜、时长、引用、额度、字幕时码、换图影响范围 | 表格通过不等于画面连贯 |
| 导演判断 | 原稿保真、观众何时得到证据、表演与剪点、不可用的拍法是否有替代 | 自审不等于真实观众反馈 |
| 真实制作 | 每个生成目标的尝试次数、第一版是否可用、最终是否剪入、费用及耗时 | 一部作品的结果不等于通用的模型排名 |

优先用多人对白、悬疑揭晓、情感表演、动作接触、跨集连续性这几类差异大的场面复核。区分文字预演、实拍观察、独立反馈，记录适用条件和反例。只把可复用的方法写回对应手册，或用脱离私有素材的独立示例说明；项目原件、未公开剧情和账户信息保留在创作工作区。
