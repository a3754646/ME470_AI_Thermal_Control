
%% Two-zone MPC starter model
clear; clc;

% Control interval (5 minutes)
Ts = 300;

% Continuous-time thermal dynamics
% States: temperature deviations from 22 C
% Inputs: normalized heating power [0, 1]
Ac = [-1/3600-1/7200,  1/7200;
       1/7200,        -1/3600-1/7200];

Bc = [1/1500, 0;
      0,      1/1500];

Cc = eye(2);
Dc = zeros(2,2);

% Discretize thermal model
plant = c2d(ss(Ac,Bc,Cc,Dc),Ts);

% Store matrices for Simulink plant block
Ad = plant.A;
Bd = plant.B;
Cd = plant.C;
Dd = plant.D;

% Create linear MPC controller
mpcobj = mpc(plant,Ts,12,3);

% Output-tracking weights
mpcobj.Weights.OutputVariables = [1 1];

% Penalize rapid actuator changes
mpcobj.Weights.ManipulatedVariablesRate = [0.1 0.1];

% HVAC constraints: cooling and heating
% -1 = 100% cooling
%  0 = HVAC off
% +1 = 100% heating

for i = 1:2
    mpcobj.MV(i).Min = -1;
    mpcobj.MV(i).Max = 1;
end

% Initialize Python-controlled inputs
u_python = [0; 0];

disp('MPC initialized successfully');