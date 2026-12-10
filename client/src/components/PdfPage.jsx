import { useEffect, useRef, useState } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/TextLayer.css';
import 'react-pdf/dist/Page/AnnotationLayer.css';

// Resolved by Vite at build time, so it works from file:// in the packaged app too.
pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString();

export default function PdfPage({ url, page = 1, onPageChange }) {
  const [numPages, setNumPages] = useState(null);
  const [current, setCurrent] = useState(Math.max(1, Math.floor(page)));
  const [width, setWidth] = useState(null);
  const [ratio, setRatio] = useState(612 / 792); // width / height, until the page reports its own
  const [maxHeight, setMaxHeight] = useState(() => Math.round(window.innerHeight * 0.55));
  const boxRef = useRef(null);

  useEffect(() => { onPageChange?.(current); }, [current, onPageChange]);

  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)));
    if (boxRef.current) ro.observe(boxRef.current);
    // A portrait slide at full width pushes the passage off screen: cap the page at 55% of the window.
    const onResize = () => setMaxHeight(Math.round(window.innerHeight * 0.55));
    window.addEventListener('resize', onResize);
    return () => { ro.disconnect(); window.removeEventListener('resize', onResize); };
  }, []);

  return (
    <div className="pdf">
      <div className="pdf-box" ref={boxRef}>
        <Document
          file={url}
          onLoadSuccess={({ numPages: n }) => { setNumPages(n); setCurrent((p) => Math.min(p, n)); }}
          loading={<p className="pdf-msg">Loading slides…</p>}
          error={<p className="pdf-msg">Couldn't open this PDF.</p>}
        >
          {numPages && (
            <Page
              pageNumber={current}
              width={width ? Math.floor(Math.min(width, maxHeight * ratio)) : undefined}
              onLoadSuccess={(pg) => setRatio(pg.originalWidth / pg.originalHeight)}
            />
          )}
        </Document>
      </div>
      {numPages > 1 && (
        <div className="pdf-nav">
          <button type="button" className="icon-btn" disabled={current <= 1} onClick={() => setCurrent((p) => p - 1)} aria-label="Previous page">
            <span className="material-symbols-outlined" aria-hidden="true">chevron_left</span>
          </button>
          <span>Page <span className="num">{current}</span> of <span className="num">{numPages}</span></span>
          <button type="button" className="icon-btn" disabled={current >= numPages} onClick={() => setCurrent((p) => p + 1)} aria-label="Next page">
            <span className="material-symbols-outlined" aria-hidden="true">chevron_right</span>
          </button>
        </div>
      )}
    </div>
  );
}
