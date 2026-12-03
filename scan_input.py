"""Select an observable scan image with explicit rejection diagnostics."""
import io
import math
import pymupdf
from PIL import Image

MAX_PIXELS=16_000_000

def select_image(infos,page_rect,text):
    if not infos:
        return None,None,"NO_IMAGE"
    page_rect=pymupdf.Rect(page_rect)
    if page_rect.is_empty or page_rect.get_area()<=0:
        return None,None,"INVALID_PAGE"
    entries=[]
    for info in infos:
        rect=pymupdf.Rect(info["bbox"])
        if rect.is_empty or not all(math.isfinite(v) for v in rect):
            return None,None,"INVALID_IMAGE_BOX"
        clip=rect & page_rect
        coverage=clip.get_area()/page_rect.get_area()
        entries.append((coverage,info,rect,clip))
    entries.sort(key=lambda e:-e[0])
    coverage,info,rect,clip=entries[0]
    if len(entries)>1 and (text.strip() or coverage<.90 or any(e[0]>.005 for e in entries[1:])):
        return None,None,"AMBIGUOUS_IMAGES"
    if coverage<.005:
        return None,None,"IMAGE_TOO_SMALL"
    # Permit at most 1pt of rounding drift, never silently crop real content.
    if max(abs(a-b) for a,b in zip(rect,clip))>1.0:
        return None,None,"IMAGE_OUTSIDE_PAGE"
    w,h=info.get("width",0),info.get("height",0)
    if not isinstance(w,int) or not isinstance(h,int) or w<=0 or h<=0 or w*h>MAX_PIXELS:
        return None,None,"IMAGE_PIXEL_LIMIT"
    return info,clip,None

def decode_image(data,expected):
    if not data:
        return None
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height>MAX_PIXELS or im.size!=expected:
            return None
        return im.convert("RGB")

def native_pixels(pdf,page,info):
    expected=info["width"],info["height"]
    xref=info.get("xref",0)
    if xref>0:
        try:
            data=pdf.extract_image(xref)
            if data:
                im=decode_image(data.get("image"),expected)
                if im is not None:
                    return im,"xref"
        except (RuntimeError,ValueError,OSError,KeyError):
            pass
    # Inline or unresolvable image references: use the actual embedded block
    # bytes only when the page location and dimensions identify one block.
    candidates=[]
    for block in page.get_text("dict")["blocks"]:
        if block.get("type")!=1 or (block.get("width"),block.get("height"))!=expected:
            continue
        if max(abs(a-b) for a,b in zip(block["bbox"],info["bbox"]))<=1.0:
            candidates.append(block)
    if len(candidates)==1:
        try:
            im=decode_image(candidates[0].get("image"),expected)
            if im is not None:
                return im,"image_block"
        except (RuntimeError,ValueError,OSError):
            pass
    return None,None

def rendered_pixels(page,rect,dpi):
    # Bound pixel count before rendering even on unusually large PDF pages.
    dpi=min(dpi,int(72*math.sqrt(MAX_PIXELS/max(1,rect.get_area()))*.98))
    if dpi<72:
        return None
    pix=page.get_pixmap(clip=rect,dpi=dpi,alpha=False)
    if pix.width*pix.height>MAX_PIXELS:
        return None
    with Image.open(io.BytesIO(pix.tobytes("png"))) as im:
        return im.convert("RGB")

def prepare(pdf,page):
    text=page.get_text()
    infos=page.get_image_info(xrefs=True)
    info,rect,reason=select_image(infos,page.rect,text)
    diag={"page_rect":list(page.rect),"text_chars":len(text.strip()),"image_count":len(infos),
          "images":[{k:i.get(k) for k in ("xref","bbox","width","height")} for i in infos]}
    if reason:
        return None,None,None,dict(diag,reason=reason)
    native,method=native_pixels(pdf,page,info)
    render=rendered_pixels(page,rect,240)
    if render is None:
        return None,None,None,dict(diag,reason="RENDER_PIXEL_LIMIT")
    if native is None:
        # No embedded bytes: use two page renderings rather than discard a
        # full-page scan. Recover the actual recorded aspect ratio.
        if text.strip() or rect.get_area()/page.rect.get_area()<.90:
            return None,None,None,dict(diag,reason="NATIVE_IMAGE_UNAVAILABLE")
        native=rendered_pixels(page,rect,180)
        method="two_page_renderings"
        if native is None:
            return None,None,None,dict(diag,reason="RENDER_PIXEL_LIMIT")
        w,h=info["width"],info["height"]
        factor=min(1,1800/max(w,h))
        native=native.resize((max(1,round(w*factor)),max(1,round(h*factor))),Image.Resampling.LANCZOS)
    render=render.resize(native.size,Image.Resampling.LANCZOS)
    return native,render,rect,dict(diag,reason=None,method=method,clip=list(rect))
