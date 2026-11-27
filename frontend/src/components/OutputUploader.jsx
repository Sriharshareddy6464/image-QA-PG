import ImageDropzone from "./ImageDropzone";

export default function OutputUploader({ value, onChange, onError }) {
  return (
    <ImageDropzone
      id="generated-image"
      label="Generated production image"
      hint="The frame you want QA'd against the references"
      value={value}
      onChange={onChange}
      onError={onError}
      tall
    />
  );
}
