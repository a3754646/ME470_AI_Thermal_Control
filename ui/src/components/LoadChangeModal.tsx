import type { AdditionalOccupancy, CookingActivity, ThermalLoadChange } from '../types'

interface Props {
  value: ThermalLoadChange
  onChange: (value: ThermalLoadChange) => void
  onContinue: () => void
  loading: boolean
}

export default function LoadChangeModal({ value, onChange, onContinue, loading }: Props) {
  return (
    <div className="modal-backdrop" role="presentation">
      <section className="load-modal" role="dialog" aria-modal="true" aria-labelledby="load-change-title">
        <div className="checkpoint-icon"><span>1:00</span><small>PM</small></div>
        <p className="eyebrow">SIMULATION CHECKPOINT</p>
        <h2 id="load-change-title">It’s 1:00 PM! Time to adjust your thermal loads.</h2>
        <p className="modal-description">Your HVAC simulation has reached 1:00 PM. Would you like to introduce additional heat loads from visitors or cooking activities and see how the controller responds?</p>
        <div className="modal-inputs">
          <label className="field">
            <span>Additional Occupancy (Visitors)</span>
            <select value={value.additional_occupancy} onChange={event => onChange({ ...value, additional_occupancy: Number(event.target.value) as AdditionalOccupancy })}>
              <option value={0}>0 additional people</option>
              <option value={2}>2 additional people</option>
              <option value={4}>4 additional people</option>
            </select>
          </label>
          <label className="field">
            <span>Cooking Activity</span>
            <select value={value.cooking_activity} onChange={event => onChange({ ...value, cooking_activity: event.target.value as CookingActivity })}>
              <option value="skip">Skip cooking</option>
              <option value="light">Light cooking</option>
              <option value="heavy">Heavy cooking</option>
            </select>
          </label>
        </div>
        <div className="modal-note"><i /><span>Existing simulation state and results through 1:00 PM will be preserved.</span></div>
        <button className="run-button modal-continue" onClick={onContinue} disabled={loading}>
          {loading ? <><i className="button-spinner" />Continuing simulation…</> : 'Continue Simulation'}
        </button>
      </section>
    </div>
  )
}
