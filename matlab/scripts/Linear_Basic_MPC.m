clear;
clc;
close all;

%% 1. Thermal Model Parameters

R  = 0.01;       % Thermal resistance [K/W]
C  = 5e5;        % Thermal capacitance [J/K]
Kc = 4000;       % Maximum cooling capacity [W]

%% 2. Continuous-Time State-Space Model
% C*dT/dt = (Tout - T)/R - Kc*u
% x = indoor temperature
% u(1) = compressor speed command (0–1)
% u(2) = outdoor temperature

A = -1/(R*C);

B = [-Kc/C, 1/(R*C)];

Cmat = 1;
D = [0 0];

plant = ss(A, B, Cmat, D);

%% 3. Define MPC Input Types

plant = setmpcsignals(plant, ...
    'MV', 1, ...
    'MD', 2, ...
    'MO', 1);

%% 4. Discretize Plant

Ts = 60;                   % Sampling time [s]

plant_d = c2d(plant, Ts);

%% 5. Create MPC Controller

PredictionHorizon = 120;   % 120 steps = 120 min
ControlHorizon = 10;       % 10 steps = 10 min

mpcobj = mpc(plant_d, Ts, ...
    PredictionHorizon, ControlHorizon);

%% 6. Compressor Speed Constraints

mpcobj.MV(1).Min = 0;
mpcobj.MV(1).Max = 1;

mpcobj.MV(1).RateMin = -0.1;
mpcobj.MV(1).RateMax = 0.1;

% Hard constraints
mpcobj.MV(1).MinECR = 0;
mpcobj.MV(1).MaxECR = 0;
mpcobj.MV(1).RateMinECR = 0;
mpcobj.MV(1).RateMaxECR = 0;

%% 7. MPC Objective Function Weights

mpcobj.Weights.OutputVariables = 1;
mpcobj.Weights.ManipulatedVariables = 0;
mpcobj.Weights.ManipulatedVariablesRate = 2;

%% 8. Simulation Initial Conditions

Tzone = 32;                % Initial room temperature [C]
Tout = 40;                 % Outdoor temperature [C]
Tref = 25;                 % Desired room temperature [C]

Nsim = 360;                % Simulation steps = 360 min

xplant = Tzone;

% Initialize MPC state
xmpc = mpcstate(mpcobj);
xmpc.Plant = xplant;
xmpc.LastMove = 0;

%% 9. Allocate Data Storage

T_hist = zeros(Nsim+1,1);
u_hist = zeros(Nsim,1);

T_hist(1) = Tzone;

%% 10. Closed-Loop MPC Simulation

for k = 1:Nsim

    % Current indoor temperature
    y = xplant;

    % Measured disturbance
    md = Tout;

    % Calculate optimal compressor speed
    [u, info] = mpcmove(mpcobj, xmpc, y, Tref, md);

    % Apply control input to thermal plant
    input = [u; Tout];

    xplant = plant_d.A*xplant + plant_d.B*input;

    % Store simulation results
    T_hist(k+1) = xplant;
    u_hist(k) = u;

end

%% 11. Plot Results

time_T = (0:Nsim)*Ts/60;
time_u = (0:Nsim-1)*Ts/60;

figure('Name','HVAC Linear MPC Simulation');

subplot(2,1,1);

plot(time_T, T_hist, 'b', 'LineWidth', 2);
hold on;
yline(Tref, '--r', 'Setpoint', 'LineWidth', 1.5);

xlabel('Time [min]');
ylabel('Temperature [C]');
title('Indoor Temperature Response');
legend('Indoor Temperature','Setpoint','Location','best');
grid on;

subplot(2,1,2);

stairs(time_u, u_hist, 'LineWidth', 2);
hold on;
yline(1, '--r', 'Maximum Speed');
yline(0, '--k', 'Minimum Speed');

xlabel('Time [min]');
ylabel('Compressor Speed Command');
title('MPC Compressor Speed Control');

ylim([-0.1 1.1]);
grid on;

