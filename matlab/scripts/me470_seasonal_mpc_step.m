function enable = me470_seasonal_mpc_step(Tin, Tout, Tsp, occ, previousEnable, season)
% ME470 temporary binary MPC for cooling (summer) or electric heat (winter).
% NOT the trained controller. Coefficients are provisional, not identified.
% Command = PTAC availability (0 or 1); internal thermostat still regulates.

N = 6;               % six 5-minute prediction intervals = 30 minutes
outdoorCoupling = 0.04;
hvacEffect = 0.40;
occupancyEffect = 0.015 * max(occ, 0);
wComfort = 45;
wEnergy = 0.10;
wSwitch = 0.06;

bestCost = inf;
enable = 1.0;
for sequence = 0:(2^N - 1)
    T = Tin;
    last = previousEnable;
    cost = 0;
    for k = 1:N
        u = double(bitget(uint32(sequence), k));
        Tnatural = T + outdoorCoupling * (Tout - T) + occupancyEffect;
        if strcmpi(season, 'summer')
            % Cooling only operates if the thermostat also calls for it.
            if u == 1
                Tnext = max(Tsp, Tnatural - hvacEffect);
            else
                Tnext = Tnatural;
            end
            comfortError = max(0, Tnext - (Tsp + 0.1));
        elseif strcmpi(season, 'winter')
            if u == 1
                Tnext = min(Tsp, Tnatural + hvacEffect);
            else
                Tnext = Tnatural;
            end
            comfortError = max(0, (Tsp - 0.1) - Tnext);
        else
            error('Unknown season: %s', season);
        end
        cost = cost + wComfort * comfortError^2 + wEnergy * u ...
                    + wSwitch * abs(u - last);
        T = Tnext;
        last = u;
    end
    if cost < bestCost
        bestCost = cost;
        enable = double(bitget(uint32(sequence), 1));
    end
end
end
