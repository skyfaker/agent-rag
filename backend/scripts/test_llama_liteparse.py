from liteparse import LiteParse


parser = LiteParse(
    output_format="markdown",   # "json" | "text" | "markdown"
    image_mode="placeholder",   # "placeholder" | "off" | "embed"
    extract_links=True,         # render [text](url) link syntax (default: True)
)

import os 


# print(os.curdir)

print(os.listdir('.'))
result = parser.parse("tests/test_data/table.pdf")
# print(result.text)  # rendered Markdown


pages = []
for page in getattr(result, "pages", []):
    # items = getattr(page, "text_items", [])
    # text = "\n".join(str(getattr(item, "text", item)) for item in items).strip()
    # if text:
    #     pages.append({"text": text, "page": getattr(page, "page_num", None)})

    pages.append(page.markdown)