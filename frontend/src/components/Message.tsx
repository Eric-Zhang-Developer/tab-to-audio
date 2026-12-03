interface Props {
  heading: string;
  body: string;
  onChoose: () => void;
}

export function Message({ heading, body, onChoose }: Props) {
  return (
    <>
      <div className="message" role="alert">
        <h2>{heading}</h2>
        <p>{body}</p>
      </div>
      <div>
        <button type="button" className="button" onClick={onChoose}>
          Choose another file
        </button>
      </div>
    </>
  );
}
