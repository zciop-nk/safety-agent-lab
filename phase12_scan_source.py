"""Bounded scan source acquisition with explicit diagnostic reasons.

Page render fallback is restricted to essentially image-only pages with one
dominant image occurrence. All presentations derive from the same PDF.
"""
import io
import math
import pymupdf
from PIL import Image
from structured_fallback import COUNT_TITLE

def inspect_image(page,images):
    rect=page.rect
    details={"page_rect":list(rect),"image_count":len(images),
             "images":[{k:i.get(k) for k in ("xref","bbox","width","height","transform")} for i in images]}
    if COUNT_TITLE.search(page.get_text()):
        return None,"COUNT_CHART",details
    if len(images)!=1:
        return None,"IMAGE_COUNT_NOT_ONE",details
    info=images[0]
    bbox=pymupdf.Rect(info["bbox"])
    if not all(math.isfinite(v) for v in bbox) or bbox.is_empty or bbox.is_infinite:
        return None,"INVALID_IMAGE_BBOX",details
    clip=bbox & rect
    if clip.is_empty:
        return None,"IMAGE_OUTSIDE_PAGE",details
    coverage=clip.get_area()/rect.get_area()
    retention=clip.get_area()/bbox.get_area()
    text=page.get_text().strip()
    full_scan=coverage>=.95 and retention>=.995 and not text
    details.update(coverage=coverage,retention=retention,full_scan=full_scan,text_characters=len(text))
    # A sub-point rounding overflow on a full scan is safe to clip. An
    # actually cropped or partially obscured image is not equivalent.
    if not rect.contains(bbox) and not full_scan:
        return None,"PARTIAL_IMAGE_OUTSIDE_PAGE",details
    w,h=int(info["width"]),int(info["height"])
    if min(w,h)<32 or w*h>32_000_000:
        return None,"IMAGE_DIMENSIONS_UNSUPPORTED",details
    if int(info.get("xref",0) or 0)<=0 and not full_scan:
        return None,"NO_XREF_FOR_PARTIAL_IMAGE",details
    return (info,clip,full_scan),"OK",details

def source_views(pdf,page):
    selection,reason,details=inspect_image(page,page.get_image_info(xrefs=True))
    if selection is None:
        return None,reason,details
    info,clip,full_scan=selection
    native=None
    if int(info.get("xref",0) or 0)>0:
        try:
            data=pdf.extract_image(info["xref"])
            if data:
                with Image.open(io.BytesIO(data["image"])) as im:
                    native=im.convert("RGB")
                if native.size!=(info["width"],info["height"]):
                    native=None
        except (RuntimeError,ValueError,OSError,KeyError):
            native=None
    if native is None and not full_scan:
        return None,"EMBEDDED_IMAGE_EXTRACTION_FAILED",details
    # Cap image size for OCR, keep embedded aspect to undo a stretched scan.
    w,h=info["width"],info["height"]
    scale=min(1.,2400/max(w,h))
    size=(max(1,round(w*scale)),max(1,round(h*scale)))
    def render(dpi):
        # Crop a visible original page, never fabricate source pixels.
        with Image.open(io.BytesIO(page.get_pixmap(clip=clip,dpi=dpi).tobytes("png"))) as im:
            return im.convert("RGB").resize(size,Image.Resampling.LANCZOS)
    if native is None:
        first=render(300);second=render(240)
        mode="page_render_300_240"
    else:
        first=native.resize(size,Image.Resampling.LANCZOS)
        second=render(240)
        mode="embedded_and_render_240"
    details.update(mode=mode,ocr_size=list(size),clip=list(clip),independent=False)
    return (first,second,clip), "OK",details
