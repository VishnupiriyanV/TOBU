import AppearanceSetting from '../components/AppearanceSetting';
import { SpeechSetting } from '../components/LibraryTools';
import Mascot from '../components/Mascot';
import { replayTour } from '../lib/tour';
import './SettingsPage.css';

export default function SettingsPage() {
  return (
    <div className="settings page-enter">
      <h1>Settings</h1>
      <AppearanceSetting />
      <SpeechSetting />
      <section className="lt-setting settings-help" aria-labelledby="help-title">
        <Mascot size="sm" />
        <div>
          <h2 id="help-title">New to TOBU?</h2>
          <p className="lt-note">A one-minute tour of searching, the Library and these settings.</p>
        </div>
        <button type="button" className="btn" onClick={replayTour}>Show the tour again</button>
      </section>
    </div>
  );
}
