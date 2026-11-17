function commandC = me470_seasonal_mpc_step(Tin, Tout, Tsp, occ, previousCommand, season, minute, lastDelta, futureOcc, futureCookingW, location)
% ME470 TRAINED v3 RECEDING-HORIZON SUPERVISORY MPC
% --------------------------------------------------
% Optimization runs every 5 minutes; prediction horizon is 60 minutes.
% The controlled quantity is the Zone Temperature Control heating/cooling
% thermostat setpoint (C), NOT compressor electrical power.
%
% Call through api/trained_mpc_bridge.py using the v3 trained model files.
% The learned models predict 5-minute temperature DELTA and HVAC energy.
% 81 feasible, piecewise-constant candidate trajectories are evaluated.
% 0.25 C candidate increments keep the grid manageable; actuator remains
% a continuous-valued temperature setpoint, not an ON/OFF command.
%
% NOTE: Future outside weather is held at the current Tout until a forecast
% API is integrated. Future occupants/cooking are planned values known now.
% If the guest hasn't chosen at the 1 PM checkpoint, the future event is
% intentionally NOT disclosed to the controller.
%
% Does not require the MATLAB MPC Optimization Toolbox.

if nargin ~= 11
    error('ME470 trained MPC requires 11 inputs from trained_mpc_bridge.py; restart FastAPI after installing the bridge.');
end
if ~strcmpi(char(location), 'Chicago')
    error('Trained v3 model is Chicago-only. Train a model for %s before using this controller.', char(location));
end
if strcmpi(char(season), 'summer')
    seasonLow = 22.0;
    seasonHigh = 30.0;
elseif strcmpi(char(season), 'winter')
    seasonLow = 18.0;
    seasonHigh = 24.0;
else
    error('Unknown season: %s', char(season));
end

lo = max(seasonLow, double(Tsp) - 1.0);
hi = min(seasonHigh, double(Tsp) + 1.0);
if lo > hi
    error('Visitor target %.2f C is outside the %s setpoint range.', Tsp, char(season));
end
Tin = double(Tin);
Tout = double(Tout);
Tsp = double(Tsp);
minute = double(minute);
lastDelta = double(lastDelta);
previousCommand = double(previousCommand);
if ~isfinite(previousCommand) || previousCommand < lo || previousCommand > hi
    previousCommand = min(hi, max(lo, Tsp));
end
if ~isfinite(lastDelta)
    lastDelta = 0;
end
% Avoid recursive extrapolation from an implausibly large sensor difference.
lastDelta = max(-0.6, min(0.6, lastDelta));

futureOcc = double(futureOcc(:));
futureCookingW = double(futureCookingW(:));
if numel(futureOcc) ~= 12 || numel(futureCookingW) ~= 12
    error('Future occupancy and cooking plans must each contain 12 five-minute values.');
end
if any(~isfinite([Tin; Tout; Tsp; minute; futureOcc; futureCookingW]))
    error('Nonfinite sensor/forecast input to trained MPC.');
end

persistent summerModel winterModel
if strcmpi(char(season), 'summer')
    if isempty(summerModel)
        summerModel = readStableModel('summer');
    end
    m = summerModel;
else
    if isempty(winterModel)
        winterModel = readStableModel('winter');
    end
    m = winterModel;
end

% Enumerate 3^4=81 candidate paths. Each 15-minute block can change its
% setpoint by -0.25, 0, +0.25 C relative to the previous block. Rate limit
% is therefore <=0.25 C per 5-minute sampling interval.
steps = [-1, 0, 1];
[a, b, c, d] = ndgrid(steps, steps, steps, steps);
changes = [a(:), b(:), c(:), d(:)];
nTraj = size(changes, 1);
U = zeros(nTraj, 12);
prior = previousCommand * ones(nTraj, 1);
for block = 1:4
    current = min(hi, max(lo, prior + 0.25*changes(:,block)));
    U(:, (3*block-2):(3*block)) = repmat(current, 1, 3);
    prior = current;
end

% Vectorized open-loop rollouts over all 81 candidates; no future actual
% indoor temperatures, electric power, or thermal rates are accessed.
temp = Tin * ones(nTraj, 1);
lag = lastDelta * ones(nTraj, 1);
score = zeros(nTraj, 1);
valid = true(nTraj, 1);
prevU = previousCommand * ones(nTraj, 1);
for j = 1:12
    u = U(:,j);
    phase = 2*pi * mod(minute + (j-1)*5, 1440) / 1440;
    X = featureMatrix(temp, Tout, u, futureOcc(j), futureCookingW(j), lag, phase, m.cap);
    dT = evaluateRidge(m.temp, X);
    eKwh = max(0, evaluateRidge(m.energy, X));
    newTemp = temp + dT;

    % Protect against optimization exploiting numerical extrapolation.
    valid = valid & isfinite(newTemp) & isfinite(eKwh) & ...
        (abs(newTemp - Tin) <= 4.0) & (newTemp >= 10.0) & (newTemp <= 40.0) ...
        & (eKwh <= 1.0);

    % Comfort: do not penalize cold summer nights (a cooling-only command
    % cannot warm them) or overly warm winter hours (heating only).
    comfortBand = 0.25;
    if strcmpi(char(season), 'summer')
        controllableError = max(0, newTemp - Tsp - comfortBand);
    else
        controllableError = max(0, Tsp - newTemp - comfortBand);
    end
    % Mild two-sided tracking term prevents trading large comfortable-side
    % errors for tiny predicted energy savings.
    tracking = (newTemp - Tsp).^2;
    movement = (u - prevU).^2;
    score = score + 20.0*controllableError.^2 ...
          + 0.10*tracking ...
          + 3.0*eKwh ...
          + 0.08*movement;
    temp = newTemp;
    lag = dT;
    prevU = u;
end
score(~valid) = inf;
[lowestCost, best] = min(score);
if ~isfinite(lowestCost)
    warning('ME470:ForecastInvalid', ...
        'All MPC predictions invalid. Using safe proportional fallback.');
    commandC = fallbackCommand(Tin, Tsp, previousCommand, lo, hi);
    return
end
commandC = U(best,1);
if ~isfinite(commandC) || commandC < lo || commandC > hi || ...
        abs(commandC - previousCommand) > 0.2500001
    warning('ME470:CommandInvalid', ...
        'MPC command outside constraints; using safe fallback.');
    commandC = fallbackCommand(Tin, Tsp, previousCommand, lo, hi);
end
end

function model = readStableModel(season)
    scriptDir = fileparts(mfilename('fullpath'));
    projectRoot = fileparts(fileparts(scriptDir));
    path = fullfile(projectRoot, 'energyplus', 'results', 'training_data', ...
        'full_v2', 'trained_models_stable', ...
        ['stable_v3_model_Chicago_' season '.json']);
    if ~isfile(path)
        error('Missing trained model: %s. Copy stable v3 model JSONs into this folder.', path);
    end
    model = jsondecode(fileread(path));
    if ~strcmp(model.model_version, 'ME470-stable-v3-ridge-thermal-energy') || ...
            model.step_minutes ~= 5
        error('Wrong model version or timestep in %s', path);
    end
    model.cap = double(model.nonlinear_demand_feature_cap_c);
    model.temp = model.temperature_delta_model;
    model.energy = model.hvac_energy_model;
    if numel(model.temp.feature_mean) ~= 16 || ...
            numel(model.energy.feature_mean) ~= 16
        error('Expected exactly 16 stable-v3 features in %s', path);
    end
    fprintf('ME470 trained MPC loaded: %s\n', path);
end

function out = evaluateRidge(mdl, X)
    means = double(mdl.feature_mean(:).');
    scales = double(mdl.feature_scale(:).');
    coef = double(mdl.standardized_coefficients(:));
    out = double(mdl.intercept) + ((X-means)./scales)*coef;
end

function X = featureMatrix(tin, tout, u, occupants, cookingW, lag, phase, cap)
    % Exactly matches experiments/train_stable_me470.py features() order.
    n = numel(tin);
    tout = double(tout);
    occ = double(occupants);
    cookingKW = double(cookingW)/1000.0;
    cold = max(tin-u, 0);
    hot = max(u-tin, 0);
    coldNL = min(cold, cap);
    hotNL = min(hot, cap);
    X = [tout - tin, u - tin, cold, hot, ...
         occ*ones(n,1), cookingKW*ones(n,1), lag, ...
         tout*ones(n,1), tin, cookingKW*coldNL, ...
         coldNL.^2, hotNL.^2, ...
         sin(phase)*ones(n,1), cos(phase)*ones(n,1), ...
         sin(2*phase)*ones(n,1), cos(2*phase)*ones(n,1)];
end

function u = fallbackCommand(tin, target, lastCommand, lo, hi)
    raw = max(lo, min(hi, target + 0.75*(target - tin)));
    u = max(lo, min(hi, lastCommand + max(-0.25, min(0.25, raw-lastCommand))));
end
