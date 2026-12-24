/**
 * Lock document scrolling while a modal is open without jumping the viewport.
 * Returns a cleanup function that restores original styles and scroll offset.
 */
export function lockModalScroll() {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return () => {};
  }

  const scrollY = window.scrollY || window.pageYOffset || 0;
  const scrollX = window.scrollX || window.pageXOffset || 0;
  const body = document.body;
  const html = document.documentElement;

  const prevBodyOverflow = body.style.overflow;
  const prevBodyPosition = body.style.position;
  const prevBodyTop = body.style.top;
  const prevBodyLeft = body.style.left;
  const prevBodyRight = body.style.right;
  const prevHtmlOverflow = html.style.overflow;

  html.style.overflow = "hidden";
  body.style.overflow = "hidden";
  body.style.position = "fixed";
  body.style.top = `-${scrollY}px`;
  body.style.left = "0";
  body.style.right = "0";

  return () => {
    html.style.overflow = prevHtmlOverflow;
    body.style.overflow = prevBodyOverflow;
    body.style.position = prevBodyPosition;
    body.style.top = prevBodyTop;
    body.style.left = prevBodyLeft;
    body.style.right = prevBodyRight;
    if ((scrollX !== 0 || scrollY !== 0) && typeof window.scrollTo === "function") {
      window.scrollTo(scrollX, scrollY);
    }
  };
}
