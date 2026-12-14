import './Mascot.css';

// The red panda. Decorative (alt=""): the words next to it carry the meaning.
// size: sm (40px) | md (72px) | lg (112px). mood: idle | wave | peek
export default function Mascot({ size = 'md', mood = 'idle', className = '' }) {
  return (
    <span className={`mascot mascot--${size} mascot--${mood} ${className}`} aria-hidden="true">
      <img src="./logo.svg" alt="" draggable="false" />
    </span>
  );
}
