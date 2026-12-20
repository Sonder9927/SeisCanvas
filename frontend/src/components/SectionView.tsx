import type { SectionPreviewResponse } from "../types";

interface SectionViewProps {
  section: SectionPreviewResponse;
  busy?: boolean;
}

export function SectionView({ section, busy = false }: SectionViewProps) {
  const info = section.metadata.section;
  return (
    <div className="section-fit" data-testid="section-fit">
      <img
        className={`section-fit__image${busy ? " is-busy" : ""}`}
        data-testid="section-image"
        src={section.image_url}
        draggable={false}
        alt={`剖面：${info.variable}，${info.start[1].toFixed(2)}°N ${info.start[0].toFixed(2)}°E 到 ${info.end[1].toFixed(2)}°N ${info.end[0].toFixed(2)}°E，总长 ${info.total_km.toFixed(1)} km`}
      />
    </div>
  );
}
