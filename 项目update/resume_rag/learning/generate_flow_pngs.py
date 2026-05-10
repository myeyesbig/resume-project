from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if bold:
        candidates.extend(
            [
                r"C:\Windows\Fonts\msyhbd.ttc",
                r"C:\Windows\Fonts\simhei.ttf",
                r"C:\Windows\Fonts\arialbd.ttf",
            ]
        )
    candidates.extend(
        [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    )
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


TITLE_FONT = get_font(42, bold=True)
SUBTITLE_FONT = get_font(23)
SECTION_FONT = get_font(28, bold=True)
LABEL_FONT = get_font(25, bold=True)
BODY_FONT = get_font(20)
SMALL_FONT = get_font(17)


BG = "#f5f7fb"
PANEL = "#ffffff"
PANEL_BORDER = "#d9e0ea"
TEXT = "#17324d"
SUBTEXT = "#4d6278"
LINE = "#587896"
BOX = "#ffffff"
BOX_SOFT = "#f7fbff"
BOX_SOFT_BORDER = "#6c88a9"
BOX_ACCENT = "#fff5e6"
BOX_ACCENT_BORDER = "#f0a43c"
BOX_STORAGE = "#eef8ef"
BOX_STORAGE_BORDER = "#4f8c5e"
BOX_WARN = "#fff1f1"
BOX_WARN_BORDER = "#d16d6d"


def wrapped_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    pieces = text.split("\n")
    lines: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            lines.append("")
            continue
        current = ""
        for char in piece:
            trial = current + char
            if draw.textlength(trial, font=font) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = char
        if current:
            lines.append(current)
    return lines or [text]


def draw_multiline_center(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    lines: Iterable[tuple[str, ImageFont.ImageFont, str]],
) -> None:
    x1, y1, x2, y2 = box
    rendered: list[tuple[str, ImageFont.ImageFont, str]] = []
    total_height = 0
    for text, font, fill in lines:
        bbox = draw.textbbox((0, 0), text, font=font)
        height = bbox[3] - bbox[1]
        rendered.append((text, font, fill))
        total_height += height
    total_height += max(len(rendered) - 1, 0) * 6
    cursor_y = y1 + (y2 - y1 - total_height) / 2
    for text, font, fill in rendered:
        bbox = draw.textbbox((0, 0), text, font=font)
        width = bbox[2] - bbox[0]
        height = bbox[3] - bbox[1]
        cursor_x = x1 + (x2 - x1 - width) / 2
        draw.text((cursor_x, cursor_y), text, font=font, fill=fill)
        cursor_y += height + 6


def round_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    fill: str,
    outline: str,
    radius: int = 18,
    width: int = 3,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    *,
    fill: str = LINE,
    width: int = 4,
    head: int = 12,
) -> None:
    x1, y1 = start
    x2, y2 = end
    draw.line((x1, y1, x2, y2), fill=fill, width=width)
    if x1 == x2 and y1 == y2:
        return
    import math

    angle = math.atan2(y2 - y1, x2 - x1)
    left = (
        x2 - head * math.cos(angle - math.pi / 6),
        y2 - head * math.sin(angle - math.pi / 6),
    )
    right = (
        x2 - head * math.cos(angle + math.pi / 6),
        y2 - head * math.sin(angle + math.pi / 6),
    )
    draw.polygon([(x2, y2), left, right], fill=fill)


def panel(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int) -> None:
    round_box(draw, (x, y, x + w, y + h), fill=PANEL, outline=PANEL_BORDER, radius=26, width=2)


def labeled_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str = "",
    *,
    fill: str = BOX,
    outline: str = BOX_SOFT_BORDER,
) -> None:
    round_box(draw, box, fill=fill, outline=outline)
    lines: list[tuple[str, ImageFont.ImageFont, str]] = [(title, LABEL_FONT, TEXT)]
    if subtitle:
        for line in subtitle.split("\n"):
            lines.append((line, BODY_FONT, SUBTEXT))
    draw_multiline_center(draw, box, lines)


def storage_box(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str) -> None:
    round_box(draw, box, fill=BOX_STORAGE, outline=BOX_STORAGE_BORDER)
    draw_multiline_center(draw, box, [(text, LABEL_FONT, TEXT)])


def draw_title(draw: ImageDraw.ImageDraw, title: str, subtitle: str) -> None:
    draw.text((60, 34), title, font=TITLE_FONT, fill=TEXT)
    draw.text((60, 88), subtitle, font=SUBTITLE_FONT, fill=SUBTEXT)


def offline_png() -> Path:
    image = Image.new("RGB", (1800, 960), BG)
    draw = ImageDraw.Draw(image)
    draw_title(
        draw,
        "resume_rag 离线流程图",
        "目标：把原始 PDF / TXT 文档变成可检索的知识单元，并写入本地知识库。",
    )
    panel(draw, 40, 140, 1720, 770)

    draw.text((80, 185), "页面层", font=SECTION_FONT, fill=TEXT)
    draw.text((470, 185), "核心服务层：ResumeRagService.ingest()", font=SECTION_FONT, fill=TEXT)
    draw.text((1110, 185), "本地存储", font=SECTION_FONT, fill=TEXT)

    upload = (80, 240, 320, 340)
    ingest = (80, 390, 320, 490)
    prep = (420, 240, 690, 340)
    dedup = (420, 390, 690, 490)
    load = (790, 240, 1060, 340)
    split = (790, 390, 1060, 490)
    meta = (1160, 240, 1490, 490)
    chroma = (1110, 650, 1360, 740)
    manifest = (1410, 650, 1700, 740)
    uploads = (810, 650, 1060, 740)
    log = (1410, 790, 1700, 880)

    labeled_box(draw, upload, "文档上传区", "st.file_uploader\n导入内置样例")
    labeled_box(draw, ingest, "service.ingest(files)", "触发导入主链路")
    labeled_box(draw, prep, "_prepare_files()", "读取文件 / 计算 MD5\n保存 uploads 原件")
    labeled_box(draw, dedup, "manifest_store.has_file()", "基于 file_id(MD5) 去重")
    labeled_box(draw, load, "_load_documents()", "TextLoader / PyPDFLoader")
    labeled_box(draw, split, "splitter.split_documents()", "切分为 chunks")
    labeled_box(
        draw,
        meta,
        "补齐 chunk metadata",
        "source / file_md5 / page\nsection / chunk_id / created_at\n形成可检索知识单元",
        fill=BOX_ACCENT,
        outline=BOX_ACCENT_BORDER,
    )
    storage_box(draw, uploads, "storage/uploads/")
    storage_box(draw, chroma, "storage/chroma/")
    storage_box(draw, manifest, "knowledge_manifest.json")
    storage_box(draw, log, "resume_rag.log")

    arrow(draw, (200, 340), (200, 390))
    arrow(draw, (320, 440), (420, 440))
    arrow(draw, (555, 340), (555, 390))
    arrow(draw, (690, 290), (790, 290))
    arrow(draw, (925, 340), (925, 390))
    arrow(draw, (1060, 440), (1160, 440))

    arrow(draw, (555, 340), (935, 650))
    arrow(draw, (1330, 490), (1235, 650))
    arrow(draw, (1490, 440), (1555, 650))
    arrow(draw, (200, 490), (1555, 790))

    note_box = (420, 550, 760, 840)
    round_box(draw, note_box, fill="#f8fbff", outline="#ced9e5", radius=18, width=2)
    draw.text((445, 580), "这条链路你要记住的主线", font=SECTION_FONT, fill=TEXT)
    note_lines = [
        "1. 上传文件",
        "2. 计算 MD5 并保存原文件",
        "3. 解析 PDF/TXT",
        "4. 切成 chunks",
        "5. 补齐 metadata",
        "6. 写入 Chroma 和 manifest",
    ]
    y = 635
    for line in note_lines:
        draw.text((455, y), line, font=BODY_FONT, fill=SUBTEXT)
        y += 34

    out = ROOT / "resume_rag_offline_flow.png"
    image.save(out)
    return out


def online_png() -> Path:
    image = Image.new("RGB", (1800, 1080), BG)
    draw = ImageDraw.Draw(image)
    draw_title(
        draw,
        "resume_rag 在线流程图",
        "目标：把用户问题转成证据驱动的回答，并返回答案、sources 和 debug_trace。",
    )
    panel(draw, 40, 140, 1720, 890)

    draw.text((80, 185), "页面层", font=SECTION_FONT, fill=TEXT)
    draw.text((420, 185), "核心服务层：ResumeRagService.answer()", font=SECTION_FONT, fill=TEXT)
    draw.text((1160, 185), "输出与运行时存储", font=SECTION_FONT, fill=TEXT)

    chat = (80, 250, 320, 350)
    answer_entry = (80, 410, 320, 510)
    page_show = (80, 570, 320, 720)

    clean = (420, 250, 660, 340)
    mode = (720, 250, 960, 340)
    dense = (980, 210, 1220, 300)
    sparse = (980, 330, 1220, 420)
    strategy = (1300, 230, 1640, 430)
    expand = (420, 490, 650, 580)
    fuse = (710, 490, 940, 580)
    rerank = (1000, 490, 1230, 580)
    generate = (1290, 490, 1620, 580)
    reject = (760, 640, 990, 730)
    fallback = (1080, 640, 1310, 730)

    trace = (420, 820, 700, 910)
    sources = (760, 820, 1040, 910)
    history = (1100, 820, 1460, 910)
    log = (1510, 820, 1710, 910)

    labeled_box(draw, chat, "聊天区", "st.chat_input\nprogress_callback")
    labeled_box(draw, answer_entry, "service.answer(...)", "发起问答主链路")
    labeled_box(draw, page_show, "页面展示", "聊天答案\n检索命中 sources\ndebug_trace")

    labeled_box(draw, clean, "compact_text()", "清洗输入问题")
    labeled_box(draw, mode, "_query_mode()", "factual / evaluative 分流")
    labeled_box(draw, dense, "_dense_search()", "Chroma 向量检索")
    labeled_box(draw, sparse, "_sparse_search()", "BM25 检索")
    labeled_box(
        draw,
        strategy,
        "策略判断",
        "_use_expansion()\n_reject_weak_match()\n决定增强 / 拒答 / 继续",
        fill=BOX_ACCENT,
        outline=BOX_ACCENT_BORDER,
    )
    labeled_box(draw, expand, "_expand()", "Step-back / HyDE")
    labeled_box(draw, fuse, "_fuse_rankings()", "RRF 融合排序")
    labeled_box(draw, rerank, "_rerank()", "必要时 LLM 重排")
    labeled_box(draw, generate, "_generate()", "历史 + 证据 + 当前问题\n生成回答")
    labeled_box(draw, reject, "拒答分支", "weak_match / no_context", fill=BOX_WARN, outline=BOX_WARN_BORDER)
    labeled_box(draw, fallback, "_fallback_answer()", "超时 / 异常时保底", fill=BOX_WARN, outline=BOX_WARN_BORDER)

    storage_box(draw, history, "chat_history/<session_id>.json")
    storage_box(draw, sources, "sources")
    storage_box(draw, trace, "debug_trace")
    storage_box(draw, log, "resume_rag.log")

    arrow(draw, (200, 350), (200, 410))
    arrow(draw, (200, 510), (200, 570))
    arrow(draw, (320, 460), (420, 295))
    arrow(draw, (660, 295), (720, 295))
    arrow(draw, (960, 295), (980, 255))
    arrow(draw, (960, 295), (980, 375))
    arrow(draw, (1220, 255), (1300, 285))
    arrow(draw, (1220, 375), (1300, 375))

    arrow(draw, (1470, 430), (535, 490))
    arrow(draw, (650, 535), (710, 535))
    arrow(draw, (940, 535), (1000, 535))
    arrow(draw, (1230, 535), (1290, 535))

    arrow(draw, (1115, 580), (875, 640))
    arrow(draw, (1455, 580), (1195, 640))
    arrow(draw, (875, 730), (900, 820))
    arrow(draw, (1195, 730), (560, 820))
    arrow(draw, (1455, 580), (1280, 820))
    arrow(draw, (1455, 580), (1610, 820))

    note_box = (70, 760, 345, 965)
    round_box(draw, note_box, fill="#f8fbff", outline="#ced9e5", radius=18, width=2)
    draw.text((105, 790), "这条链路要抓住的判断点", font=SECTION_FONT, fill=TEXT)
    note_lines = [
        "1. 先做 Dense + BM25 检索",
        "2. factual 才可能走查询增强",
        "3. evaluative 更保守，先防硬答",
        "4. 候选融合后再决定是否拒答",
        "5. 生成超时会走 fallback",
    ]
    y = 840
    for line in note_lines:
        for wrapped in wrapped_lines(draw, line, BODY_FONT, 225):
            draw.text((105, y), wrapped, font=BODY_FONT, fill=SUBTEXT)
            y += 28
        y += 6

    out = ROOT / "resume_rag_online_flow.png"
    image.save(out)
    return out


def main() -> None:
    offline = offline_png()
    online = online_png()
    print(f"generated: {offline}")
    print(f"generated: {online}")


if __name__ == "__main__":
    main()
