from pathlib import Path

import pytest
from playwright.sync_api import Page

BASE_TEST_DIR = Path(__file__).parent / "testdata" / "agent-fixtures"
URL = "http://localhost:5173/"

test_cases = [
    ("docx-minimal-v01.docx", "提取这份文档的会议纪要"),
    ("pdf-minimal-v01.pdf", "分点总结文档核心内容"),
    ("xlsx-minimal-v01.xlsx", "提取表格里的关键数据"),
    ("csv-minimal-v01.csv", "统计表格内条目数量，简单说明"),
    ("pptx-minimal-v01.pptx", "提炼PPT的核心观点"),
    ("txt-minimal-v01.txt", "提取文档中的待办事项"),
    ("png-minimal-v01.png", "描述图片里包含的内容"),
]


@pytest.mark.parametrize("file_name, prompt_text", test_cases)
def test_upload_and_parse(page: Page, file_name, prompt_text):
    file_path = BASE_TEST_DIR / file_name
    print(f"\n===== 开始测试 | 文件: {file_name} | 指令: {prompt_text} =====")

    page.goto(URL)

    # 临时定位（当前可用）
    file_input = page.locator("input[type='file']")
    prompt_input = page.get_by_role("textbox", name="输入指令")
    submit_btn = page.get_by_role("button", name="上传并解析")
    result_area = page.locator("div[class*='result']")
    clear_btn = page.get_by_role("button", name="清空")

    # file_input = page.get_by_test_id("file-upload-input")
    # prompt_input = page.get_by_test_id("prompt-input")
    # submit_btn = page.get_by_test_id("upload-submit-btn")
    # result_area = page.get_by_test_id("result-display-area")
    # clear_btn = page.get_by_test_id("clear-btn")

    file_input.set_input_files(file_path)
    prompt_input.fill(prompt_text)
    submit_btn.click()

    result_area.wait_for(timeout=30000)
    result_text = result_area.text_content()
    print(f"✅ 返回结果：\n{result_text}\n")

    clear_btn.click()
    page.wait_for_timeout(1000)
