"""可选浏览器回归。启动本地工作台后运行 python tests/verify_downloads.py --port 59111。
单独使用已有的 Playwright 和 Chrome，下载文件保存在临时浏览器上下文中。
"""
import argparse
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / 'paperdock' / 'web'
SAMPLES = [WEB / 'certificate.jpg', WEB / 'card.jpg']


def switch_tool(page, tool):
    page.locator(f'[data-tool={tool}]').click()
    expect(page.locator(f'[data-panel={tool}]')).to_be_visible()


def download(page, button, name):
    with page.expect_download(timeout=5000) as event:
        button.click()
    file = event.value
    assert file.suggested_filename == name, (file.suggested_filename, name)
    data = file.path().read_bytes()
    print(name, len(data), flush=True)
    return data


def rename(page, button, name):
    button.click()
    page.locator('#renameInput').fill(name)
    page.locator('#renameInput').press('Enter')
    expect(page.locator('#renameDialog')).not_to_be_visible()


def check_layout(page, kind, shots):
    for width in (1280, 1024, 768, 390, 360, 320):
        page.set_viewport_size({'width':width, 'height':880})
        if shots and width in (1280, 390):
            page.screenshot(path=shots / f'{kind}-{width}.png', full_page=True)
            if kind == 'scan' and width == 390:
                page.locator('#workspace .output').screenshot(path=shots / 'scan-actions.png')
        clipped = page.evaluate('''() => [...document.querySelectorAll(
          'main .tools, main .output, .fileRow, .queue-title, .actions, #renameDialog, main .btn, .setting'
        )].filter(e => e.clientWidth && e.scrollWidth > e.clientWidth + 1)
        .map(e => [e.id || e.className, e.scrollWidth, e.clientWidth])''')
        assert not clipped, (kind, width, clipped)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (kind, width)
        if kind == 'scan' and width >= 1024:
            assert page.locator('#status').bounding_box()['height'] < 32
            assert page.locator('#scanActions').bounding_box()['height'] <= 42
    page.set_viewport_size({'width':1280, 'height':880})


def check_compress(page, shots):
    page.locator('#compressInput').set_input_files(SAMPLES)
    expect(page.locator('#compressCount')).to_have_text('已完成 2 / 2')
    rows = page.locator('#compressed .fileRow')
    first, second = rows.nth(0), rows.nth(1)
    def get(row):
        return row.get_by_role('button', name='下载 JPG')
    a = download(page, get(first), 'certificate.jpg')
    b = download(page, get(second), 'card.jpg')
    assert a != b and all(img.startswith(b'\xff\xd8') and len(img) <= 150000 for img in (a,b))
    edit = first.get_by_role('button', name=re.compile('重命名'))
    edit.click()
    field = page.locator('#renameInput')
    for invalid in ('   ', '..', '证/件'):
        field.fill(invalid)
        field.press('Enter')
        expect(page.locator('#renameError')).to_be_visible()
    field.press('Escape')
    expect(first.locator('strong')).to_have_text('certificate.jpg')
    rename(page, edit, '结业证.jpg')
    check_layout(page, 'compress', shots)
    assert download(page, get(first), '结业证.jpg') == a
    assert download(page, get(second), 'card.jpg') == b
    first.get_by_text('加入打包', exact=True).click()
    page.locator('#packImages').click()
    assert page.locator('#badge').text_content() == '2', page.locator('#badge').text_content()
    rename(page, page.locator('#renameCompressZip'), '限额图片.zip')
    with ZipFile(io.BytesIO(download(page, page.locator('#compressZip'), '限额图片.zip'))) as z:
        assert z.namelist() == ['01-结业证.jpg', '02-card.jpg']
        assert [z.read(n) for n in z.namelist()] == [a, b]
    page.locator('#limit').fill('75')
    page.locator('#recompress').click()
    expect(page.locator('#compressCount')).to_have_text('已完成 2 / 2')
    assert len(download(page, get(first), '结业证.jpg')) <= 75000
    switch_tool(page, 'pack')
    page.locator('#packed img').first.click()
    expect(page.locator('#packPreviewImage')).to_be_visible()
    page.keyboard.press('Escape')
    check_layout(page, 'pack', shots)
    with ZipFile(io.BytesIO(download(page, page.locator('#makeZip'), '材料.zip'))) as z:
        assert z.namelist() == ['材料/结业证.jpg', '材料/card.jpg']
        assert [z.read(n) for n in z.namelist()] == [a,b]
    page.locator('#emptyPack').click()
    switch_tool(page, 'compress')
    page.locator('#emptyImages').click()
    page.locator('#limit').fill('50000')  # 直通 JPEG，核对收到的档位和原始字节


def check_scan(page, shots):
    posts = []
    page.on('request', lambda req: posts.append((req.url, req.headers.get('x-enhancement-level'))) if req.method == 'POST' else None)
    switch_tool(page, 'scan')
    page.locator('#tryCard').click()
    expect(page.locator('#savePng')).to_be_visible(timeout=30000)
    expect(page.locator('#renameScanZip')).to_be_hidden()
    check_layout(page, 'card', shots)
    rename(page, page.locator('#renameScan'), '卡片.pdf')
    jpg = download(page, page.locator('#saveImage'), '卡片.jpg')
    assert download(page, page.locator('#savePng'), '卡片.png').startswith(b'\x89PNG')
    pdf = download(page, page.locator('#savePdf'), '卡片.pdf')
    assert pdf.startswith(b'%PDF')
    page.locator('#reportButton').click()
    report = json.loads(download(page, page.locator('#saveReport'), '卡片.json'))
    assert report['pdf'] == '卡片.pdf' and report['enhancement_level'] == 2
    page.keyboard.press('Escape')
    page.locator('#sendPack').click()
    page.locator('#sendCompress').click()
    get = page.locator('#compressed').get_by_text('下载 JPG')
    assert download(page, get.first, '卡片.jpg') == jpg
    switch_tool(page, 'scan')
    level = page.locator('#enhancementLevel')
    expect(level).to_be_visible()
    expect(level).to_have_value('2')
    level.press('ArrowRight')
    expect(level).to_have_value('3')
    expect(page.locator('#saveImage')).to_be_enabled(timeout=30000)
    assert posts[-1][1] == '3', posts
    page.locator('#reportButton').click()
    changed = json.loads(download(page, page.locator('#saveReport'), '卡片.json'))
    assert changed['enhancement_level'] == 3, (posts, changed['enhancement_level'])
    page.keyboard.press('Escape')
    enhanced = download(page, page.locator('#saveImage'), '卡片.jpg')
    enhanced_pdf = download(page, page.locator('#savePdf'), '卡片.pdf')
    assert enhanced != jpg and enhanced_pdf != pdf
    page.locator('#sendCompress').click()
    assert download(page, get.nth(1), '卡片.jpg') == enhanced
    switch_tool(page, 'scan')
    page.locator('#sendPack').click()
    before = len(posts)
    level.press('ArrowLeft')
    expect(level).to_have_value('2')
    assert download(page, page.locator('#saveImage'), '卡片.jpg') == jpg
    assert len(posts) == before
    page.locator('#files').set_input_files(SAMPLES[0])
    expect(page.locator('#zipAll')).to_be_enabled(timeout=30000)
    rename(page, page.locator('#renameScan'), '很长的证书文件名称' * 7)
    check_layout(page, 'scan', shots)
    rename(page, page.locator('#renameScan'), '毕业证')
    rename(page, page.locator('#renameScanZip'), '扫描归档')
    with ZipFile(io.BytesIO(download(page, page.locator('#zipAll'), '扫描归档.zip'))) as z:
        assert z.testzip() is None and len(z.namelist()) == 7
        assert z.read('01-卡片.jpg') == jpg and z.read('01-卡片.pdf') == pdf
        assert json.loads(z.read('02-毕业证.json'))['output'] == '02-毕业证.jpg'
    page.locator('#sendBatch').click()
    switch_tool(page, 'pack')
    page.locator('#pkgName').fill('复核')
    with ZipFile(io.BytesIO(download(page, page.locator('#makeZip'), '复核.zip'))) as z:
        assert z.namelist() == ['复核/卡片.pdf', '复核/卡片(2).pdf', '复核/毕业证.pdf']
        assert z.read('复核/卡片.pdf') == pdf and z.read('复核/卡片(2).pdf') == enhanced_pdf
    page.locator('#emptyPack').click()


def check_merge_extract(page, shots):
    switch_tool(page, 'merge')
    page.locator('#frontInput').set_input_files(SAMPLES[1])
    page.locator('#backInput').set_input_files(SAMPLES[1])
    expect(page.locator('#cardPdf')).to_be_disabled()
    expect(page.locator('#generateCard')).to_be_enabled()
    expect(page.locator('.slot img:visible')).to_have_count(2)
    page.locator('#cardEnhancementLevel').press('ArrowLeft')
    expect(page.locator('#cardEnhancementLevel')).to_have_value('1')
    expect(page.locator('#enhancementLevel')).to_have_value('2')
    page.locator('#generateCard').click()
    expect(page.locator('#cardPdf')).to_be_enabled(timeout=45000)
    rename(page, page.locator('#renameCard'), '双面卡片')
    check_layout(page, 'merge', shots)
    jpg = download(page, page.locator('#cardJpg'), '双面卡片.jpg')
    pdf = download(page, page.locator('#cardPdf'), '双面卡片.pdf')
    assert jpg in pdf and pdf.startswith(b'%PDF')
    page.locator('#cardZip').click()
    page.locator('#cardZip').click()
    expect(page.locator('#badge')).to_have_text('1')
    page.locator('#doScan').uncheck()
    expect(page.locator('#cardEnhancementLevel')).to_be_disabled()
    expect(page.locator('#cardPdf')).to_be_disabled()
    page.locator('#generateCard').click()
    expect(page.locator('#mergeStatus')).to_contain_text('未扫描')
    assert download(page, page.locator('#cardPdf'), '双面卡片.pdf') != pdf
    switch_tool(page, 'extract')
    page.locator('#extractInput').set_input_files({'name':'双面卡片.pdf', 'mimeType':'application/pdf', 'buffer':pdf})
    rows = page.locator('#extracted .fileRow')
    expect(rows).to_have_count(2)
    rename(page, rows.nth(1).locator('.rename'), '提取图片')
    check_layout(page, 'extract', shots)
    assert download(page, rows.nth(1).get_by_text('下载', exact=True), '提取图片.jpg') == jpg
    rename(page, page.locator('#renameExtractZip'), '已提取')
    with ZipFile(io.BytesIO(download(page, page.locator('#extractZip'), '已提取.zip'))) as z:
        assert z.read('01-双面卡片.pdf') == pdf and z.read('02-提取图片.jpg') == jpg
    rows.nth(1).get_by_text('加入打包').click()
    switch_tool(page, 'pack')
    expect(page.locator('#packed img')).to_have_count(2)
    page.locator('#packed input').last.fill('最终图片.jpg')
    with ZipFile(io.BytesIO(download(page, page.locator('#makeZip'), '复核.zip'))) as z:
        assert z.read('复核/双面卡片.pdf') == pdf and z.read('复核/最终图片.jpg') == jpg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width': 1280, 'height': 880})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_default_timeout(5000)
        page.goto(f'http://127.0.0.1:{args.port}/#compress')
        expect(page.locator('#compressPanel')).to_be_visible()
        try:
            check_compress(page, args.screenshots)
            check_scan(page, args.screenshots)
            check_merge_extract(page, args.screenshots)
        finally:
            browser.close()
            assert not errors, errors


if __name__ == '__main__':
    main()
