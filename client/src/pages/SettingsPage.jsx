import { SpeechSetting } from '../components/LibraryTools';
import './SettingsPage.css';

export default function SettingsPage() {
  return (
    <div className="settings">
      <h1>Settings</h1>
      <SpeechSetting />
    </div>
  );
}
