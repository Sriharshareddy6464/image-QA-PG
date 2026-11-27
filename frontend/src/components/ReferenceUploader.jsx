import ImageDropzone from "./ImageDropzone";

const REFERENCES = [
  {
    key: "characterReference",
    id: "character-reference",
    label: "Character sheet",
    hint: "Identity, wardrobe and props lock",
  },
  {
    key: "environmentReference",
    id: "environment-reference",
    label: "Environment sheet",
    hint: "Set layout, materials and lighting",
  },
  {
    key: "mastershotReference",
    id: "mastershot-reference",
    label: "Mastershot",
    hint: "Framing, angle and camera language",
  },
];

export default function ReferenceUploader({ values, onChange, onError }) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      {REFERENCES.map((reference) => (
        <ImageDropzone
          key={reference.key}
          id={reference.id}
          label={reference.label}
          hint={reference.hint}
          value={values[reference.key]}
          onChange={(file) => onChange(reference.key, file)}
          onError={onError}
        />
      ))}
    </div>
  );
}
