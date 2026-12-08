"""Offline Playwright capture of visible affordances and pixel evidence."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
from typing import Any
from contracts import ActionCandidate, SnapshotStamp, digest


FIXTURE_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pixel affordance fixture</title>
<style>
html,body{margin:0;width:360px;height:180px}body{box-sizing:border-box;padding:18px;background:#f4f1e8;color:#18212b;font:15px Arial,sans-serif}
button,[role=button]{margin-right:8px;padding:9px 12px;border:1px solid #243447;border-radius:4px;background:#d9e7f3;color:#18212b;font:inherit}
button:disabled{opacity:.45}#status{margin-top:18px;min-height:22px}
</style></head>
<body><main>
<button id="advance" data-action="advance" aria-label="Advance workspace">Advance workspace</button>
<button id="locked" data-action="locked" aria-label="Locked action" disabled>Locked action</button>
<div id="custom" role="button" data-action="custom" aria-label="Custom action">Custom action</div>
<button id="hidden" data-action="hidden" style="display:none">Hidden action</button>
<p id="status">A stable offline visual Ground</p>
</main><script>
let sourceRevision=0;
window.bumpSourceRevision=()=>{sourceRevision+=1;};
window.readFixtureRevision=()=>sourceRevision;
</script></body></html>"""


@dataclass(frozen=True)
class BrowserGround:
    stamp: SnapshotStamp
    png: bytes
    dom: str
    accessibility: str
    candidates: tuple[ActionCandidate, ...]


def capture_affordances(page: Any, *, source_id: str, ground_version: str,
                        source_revision: int, intention_id: str,
                        intention_revision: int) -> BrowserGround:
    """Capture PNG, DOM and accessibility independently, then identify visible controls."""
    png = page.screenshot(full_page=True, animations="disabled")
    dom = page.locator("body").evaluate("(element) => element.outerHTML")
    accessibility = page.locator("body").aria_snapshot()
    channels = {
        "png_sha256": hashlib.sha256(png).hexdigest(),
        "dom_sha256": hashlib.sha256(dom.encode("utf-8")).hexdigest(),
        "accessibility_sha256": hashlib.sha256(accessibility.encode("utf-8")).hexdigest(),
    }
    frame_digest = digest({"schema": "pixel.visual-frame.v1", **channels})
    stamp = SnapshotStamp(source_id, ground_version, source_revision,
                          intention_id, intention_revision, frame_digest)
    controls = page.locator("button, [role='button']").evaluate_all(
        """(elements) => elements.map((element) => {
          const style=window.getComputedStyle(element), rect=element.getBoundingClientRect();
          const native=element.tagName.toLowerCase()==="button";
          const visible=element.isConnected && rect.width>0 && rect.height>0
            && style.display!=="none" && style.visibility!=="hidden";
          const ariaDisabled=element.getAttribute("aria-disabled");
          let enabled=null;
          if(native) enabled=!element.disabled;
          else if(ariaDisabled!==null) enabled=ariaDisabled.toLowerCase()!=="true";
          return {visible,id:element.id||"",operation:element.getAttribute("data-action")||"",
            role:element.getAttribute("role")||(native?"button":""),enabled,
            name:(element.getAttribute("aria-label")||element.innerText||element.textContent||"").trim()};
        })"""
    )
    candidates=[]
    for control in controls:
        if not control["visible"] or not control["id"] or not control["operation"]:
            continue
        if control["role"] != "button" or not control["name"]:
            continue
        candidates.append(ActionCandidate(
            stamp, control["id"], control["operation"], control["role"],
            control["name"], control["enabled"],
        ))
    return BrowserGround(stamp, png, dom, accessibility, tuple(candidates))
