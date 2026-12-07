% Smoke test trained stable-v3 MPC without EnergyPlus or FastAPI.
% Run from MATLAB Command Window:
%   addpath('matlab/scripts')
%   me470_test_trained_mpc

onesOcc = 2*ones(1,12);
noCooking = zeros(1,12);

uSummer = me470_seasonal_mpc_step(24.25, 30.0, 24.0, 2, 24.0, ...
    'summer', 600, 0.03, onesOcc, noCooking, 'Chicago');
assert(isscalar(uSummer) && isfinite(uSummer));
assert(uSummer >= 23.0 && uSummer <= 25.0);
assert(abs(uSummer - 24.0) <= 0.25000001);

uWinter = me470_seasonal_mpc_step(21.65, -3.0, 22.0, 2, 22.0, ...
    'winter', 600, -0.02, onesOcc, noCooking, 'Chicago');
assert(isscalar(uWinter) && isfinite(uWinter));
assert(uWinter >= 21.0 && uWinter <= 23.0);
assert(abs(uWinter - 22.0) <= 0.25000001);

withGuests = [2*ones(1,3), 6*ones(1,9)];
withCooking = [zeros(1,3), 1800*ones(1,9)];
uEvent = me470_seasonal_mpc_step(23.9, 30.0, 24.0, 2, 24.0, ...
    'summer', 765, 0.02, withGuests, withCooking, 'Chicago');
assert(isscalar(uEvent) && isfinite(uEvent));
assert(uEvent >= 23.0 && uEvent <= 25.0);
assert(abs(uEvent - 24.0) <= 0.25000001);

fprintf('PASS: trained MPC MATLAB function loaded and returned constrained commands.\n');
fprintf('Summer command: %.2f C\n', uSummer);
fprintf('Winter command: %.2f C\n', uWinter);
fprintf('Illustrative announced event command: %.2f C\n', uEvent);
