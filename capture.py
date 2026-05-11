
class Capture:
    def __init__(self, url: str, distilled_dom: str, bbox_2d: str, screen_size: str, action: str, selector: str, selector_text: str, screenshot_filename: str, screenshot_buffer=None):
        self.url = url
        self.distilled_dom = distilled_dom
        self.bbox_2d = bbox_2d
        self.screen_size = screen_size,
        self.action = action
        self.selector = selector
        self.selector_text = selector_text
        self.screenshot_filename = screenshot_filename
        self.screenshot_buffer = screenshot_buffer if screenshot_buffer is not None else []